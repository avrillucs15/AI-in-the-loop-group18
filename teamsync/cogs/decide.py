import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from teamsync.ai import summarizer
from teamsync.db import decisions, stances, summaries
from teamsync.models import Decision, Stance
from teamsync.ui import reveal as reveal_ui
from teamsync.ui.progress import build_progress_text
from teamsync.ui.record_view import RECORD_BUTTON_PREFIX, handle_record_click, make_record_view
from teamsync.ui.stance_form import STANCE_BUTTON_PREFIX, handle_stance_click, make_stance_view

TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")
DEADLINE_FORMAT = "%Y-%m-%d %H:%M"
DEFAULT_DEADLINE = timedelta(hours=24)
MAX_OPTIONS = 3              # Discord 一則訊息最多 5 列元件，B 的表態表單每個選項佔一列
QUESTION_MAX_LEN = 200
OPTION_MAX_LEN = 80          # B 的立場選單會顯示選項文字，Discord 選單標籤上限 100 字
THREAD_NAME_MAX_LEN = 100    # Discord 討論串名稱上限
THREAD_ARCHIVE_MINUTES = 10080  # 7 天；決定可能開好幾天，避免討論串提早封存
DEADLINE_CHECK_SECONDS = 60     # 每隔多久檢查一次有沒有決定到期
MAX_AUTO_REVEAL_ATTEMPTS = 3    # 同一個決定自動揭曉連續失敗幾次後就放棄，避免每分鐘重試洗版
SUMMARY_TIMEOUT_SECONDS = 30   # Anthropic SDK 預設要等 10 分鐘，揭曉不能卡這麼久

log = logging.getLogger(__name__)


# ---------- 純函式：輸入驗證與文字（tests/test_decisions.py 測這些） ----------

def parse_question(raw: str | None) -> str:
    question = (raw or "").strip()
    if not question:
        raise ValueError("問題不能空白。")
    return question


def parse_options(raw: list[str | None]) -> list[str]:
    """去掉空白欄位後要剩 2–3 個、且不重複的選項。"""
    options = [o.strip() for o in raw if o and o.strip()]
    if len(options) < 2:
        raise ValueError("至少要填 2 個選項。")
    if len(options) > MAX_OPTIONS:
        raise ValueError(f"最多 {MAX_OPTIONS} 個選項。")
    if len(set(options)) != len(options):
        raise ValueError("選項不能重複。")
    return options


def parse_deadline(raw: str | None, now: datetime) -> datetime:
    """留空 = 24 小時後；否則以台灣時間解析 YYYY-MM-DD HH:MM。回傳 UTC 時間。期限到時由 DecideCog 的檢查迴圈自動揭曉。"""
    text = (raw or "").strip()
    if not text:
        return now + DEFAULT_DEADLINE
    try:
        deadline = datetime.strptime(text, DEADLINE_FORMAT).replace(tzinfo=TAIPEI)
    except ValueError:
        raise ValueError("期限格式須為 YYYY-MM-DD HH:MM，或留空表示 24 小時後。") from None
    if deadline <= now:
        raise ValueError("期限必須晚於現在。")
    return deadline.astimezone(timezone.utc)


def format_decision(decision: Decision) -> str:
    ts = int(decision.deadline.timestamp())
    lines = [f"**決定 #{decision.id}：{decision.question}**"]
    lines += [f"{o.label}. {o.text}" for o in decision.options]
    lines.append(f"期限：<t:{ts}:F>（<t:{ts}:R>）")
    lines.append(f"期限到時會自動揭曉；提議者 <@{decision.proposer_id}> 也可以提前用 `/reveal {decision.id}` 揭曉。")
    lines.append("請到討論串按「表態」，揭曉前只有你自己看得到內容。")
    return "\n".join(lines)


def thread_name(decision: Decision) -> str:
    return f"#{decision.id} {decision.question}"[:THREAD_NAME_MAX_LEN]


def reveal_error(decision: Decision | None, user_id: int) -> str | None:
    """不能揭曉時回傳原因，可以揭曉時回傳 None。"""
    if decision is None:
        return "找不到這個決定。"
    if user_id != decision.proposer_id:
        return "只有提議者可以揭曉。"
    if decision.status != decisions.STATUS_OPEN:
        return "這個決定已經揭曉過了。"
    return None


# ---------- 揭曉（/reveal 與之後的自動到期揭曉共用） ----------

async def reveal_channel(bot: discord.Client, decision: Decision):
    """揭曉發在該決定的討論串；沒有討論串（開串失敗的備援情況）就發在發起決定的頻道。"""
    for channel_id in (decision.thread_id, decision.channel_id):
        if not channel_id:
            continue
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except discord.HTTPException:
                channel = None
        if channel is not None:
            return channel
    raise LookupError(f"決定 #{decision.id} 找不到可以發揭曉訊息的頻道")


async def summary_points(decision: Decision, rows: list[Stance]) -> list[str] | None:
    """揭曉結果要放的 AI 重點；AI 失敗、逾時或任何錯誤都回傳 None，不讓 AI 害揭曉失敗。"""
    try:
        return await asyncio.wait_for(summarizer.summarize_stances(decision, rows), SUMMARY_TIMEOUT_SECONDS)
    except Exception:
        log.exception("決定 #%s 的 AI 整理失敗，揭曉結果改顯示「暫時無法使用」", decision.id)
        return None


async def save_points(decision: Decision, points: list[str] | None) -> None:
    """揭曉訊息發出後才存，/conclude 會用 get_published_points() 讀回；存檔失敗只記 log，揭曉照樣成立。"""
    if points == []:          # 沒有實質顧慮，不發布空摘要（#17）
        return
    try:
        if points is None:
            await summaries.save_summary(decision.id, [], "failed")
        else:
            await summaries.save_summary(decision.id, points, "published")
    except Exception:
        log.exception("決定 #%s 的 AI 整理存檔失敗", decision.id)


@dataclass
class RevealResult:
    points: list[str] | None   # 放進揭曉結果的 AI 重點：None = AI 失敗；[] = 沒有實質顧慮
    had_concerns: bool         # 有沒有保留／反對理由送給 AI；和 points == [] 一起看，才分得出是不是 AI 判斷沒有實質顧慮


async def reveal_decision(bot: discord.Client, decision: Decision) -> RevealResult:
    """把決定改成 revealed，並在討論串發揭曉結果（人數 + AI 整理）與「看表決紀錄」按鈕。

    不依賴 interaction，之後期限到自動揭曉也能直接呼叫。
    改狀態、讀表態、找頻道、發訊息任一步失敗都會退回 open 並把例外往上拋；
    AI 整理失敗不算失敗，揭曉結果會顯示「AI 整理暫時無法使用」。
    回傳 RevealResult：AI 重點，以及有沒有理由送給 AI（給呼叫端決定要怎麼告訴提議者）。
    """
    # 改狀態要在查資料、發訊息之前：揭曉過程中有人按表態，B 的 is_open() 檢查就會擋下
    await decisions.set_status(decision.id, decisions.STATUS_REVEALED)
    decision.status = decisions.STATUS_REVEALED
    try:
        rows = await stances.get_stances(decision.id)
        target = await reveal_channel(bot, decision)     # 先確定發得出去，才花一次 AI 呼叫
        points = await summary_points(decision, rows)
        # 揭曉結果只有人數與 AI 整理、不列名字；理由原文放在按鈕背後的表決紀錄
        await target.send(embed=reveal_ui.build_reveal_embed(decision, rows, points),
                          view=make_record_view(decision.id),
                          allowed_mentions=discord.AllowedMentions.none())
    except BaseException:     # 連取消也要退回，不然決定會卡在 revealed
        await decisions.set_status(decision.id, decisions.STATUS_OPEN)
        decision.status = decisions.STATUS_OPEN
        raise
    await save_points(decision, points)
    return RevealResult(points, bool(summarizer.concerns_from_stances(decision, rows)))


# ---------- /decide 的表單與流程 ----------

class DecideModal(discord.ui.Modal, title="發起決定"):
    # Discord 表單最多 5 個欄位：問題 + 3 個選項 + 期限，剛好用滿
    question = discord.ui.TextInput(label="問題", style=discord.TextStyle.paragraph,
                                    max_length=QUESTION_MAX_LEN)
    option_a = discord.ui.TextInput(label="選項 A", max_length=OPTION_MAX_LEN)
    option_b = discord.ui.TextInput(label="選項 B", max_length=OPTION_MAX_LEN)
    option_c = discord.ui.TextInput(label="選項 C（選填）", max_length=OPTION_MAX_LEN, required=False)
    deadline = discord.ui.TextInput(label="期限（台灣時間，選填）", required=False, max_length=16,
                                    placeholder="YYYY-MM-DD HH:MM；留空 = 24 小時後")

    async def on_submit(self, interaction: discord.Interaction):
        try:
            question = parse_question(self.question.value)
            options = parse_options([self.option_a.value, self.option_b.value, self.option_c.value])
            deadline = parse_deadline(self.deadline.value, datetime.now(timezone.utc))
        except ValueError as e:
            await interaction.response.send_message(f"{e} 請重新輸入 `/decide`。", ephemeral=True)
            return
        await post_decision(interaction, question, options, deadline)


async def post_decision(interaction: discord.Interaction, question: str, options: list[str],
                        deadline: datetime) -> None:
    """存決定 → 頻道發摘要 → 開討論串 → 討論串首則訊息（表態人數 + 表態按鈕）→ set_message()"""
    decision = await decisions.create_decision(
        interaction.guild_id, interaction.channel_id, interaction.user.id, question, options, deadline)
    text = format_decision(decision)
    no_ping = discord.AllowedMentions.none()
    await interaction.response.send_message(text, allowed_mentions=no_ping)
    summary = await interaction.original_response()
    progress = build_progress_text(decision, [])
    try:
        thread = await summary.create_thread(name=thread_name(decision),
                                             auto_archive_duration=THREAD_ARCHIVE_MINUTES)
        first = await thread.send(progress, view=make_stance_view(decision.id), allowed_mentions=no_ping)
        await decisions.set_message(decision.id, thread.id, first.id)
    except discord.HTTPException:
        # 開不了討論串（多半是 bot 缺「建立公開討論串」權限）時，把按鈕放回頻道訊息，至少還能表態
        await summary.edit(content=f"{text}\n\n{progress}", view=make_stance_view(decision.id),
                           allowed_mentions=no_ping)
        await decisions.set_message(decision.id, None, summary.id)
        await interaction.followup.send(
            "無法開討論串（bot 可能缺少「建立公開討論串」權限），表態按鈕改放在這則訊息上。", ephemeral=True)


class DecideCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._auto_failures: dict[int, int] = {}   # 決定編號 → 自動揭曉失敗次數（只存在記憶體，重啟後歸零）

    async def cog_load(self):
        self.check_deadlines.start()

    async def cog_unload(self):
        self.check_deadlines.cancel()

    @tasks.loop(seconds=DEADLINE_CHECK_SECONDS)
    async def check_deadlines(self):
        try:
            expired = await decisions.list_expired(datetime.now(timezone.utc))
        except Exception:
            log.exception("檢查期限失敗")   # 不讓例外跑出去，否則整個迴圈會停掉
            return
        for decision in expired:
            await self._auto_reveal(decision)

    @check_deadlines.before_loop
    async def _before_check_deadlines(self):
        await self.bot.wait_until_ready()

    async def _auto_reveal(self, decision: Decision) -> None:
        """期限到了自動揭曉。步驟與 /reveal 相同，只是沒有提議者的互動可以回覆，結果只寫 log。"""
        if self._auto_failures.get(decision.id, 0) >= MAX_AUTO_REVEAL_ATTEMPTS:
            return
        # 先搶揭曉權：提議者剛好同時用 /reveal 時，只有一邊會成功，不會揭曉兩次
        if not await decisions.claim_reveal(decision.id):
            return
        decision.status = decisions.STATUS_REVEALED
        try:
            channel = self.bot.get_channel(decision.channel_id) or await self.bot.fetch_channel(decision.channel_id)
            rows = await self._reveal(decision, channel.guild, channel)
        except Exception:
            self._auto_failures[decision.id] = self._auto_failures.get(decision.id, 0) + 1
            log.exception("決定 #%s 期限到自動揭曉失敗（第 %s 次）", decision.id, self._auto_failures[decision.id])
            return
        log.info("決定 #%s 期限到，已自動揭曉", decision.id)
        try:
            await summarizer.run_summary_flow(self.bot, decision, rows)
        except Exception:
            log.exception("決定 #%s 的 AI 整理流程失敗", decision.id)

    async def _reveal(self, decision: Decision, guild: discord.Guild, fallback_channel) -> list[Stance]:
        """揭曉的共用步驟：發揭曉訊息。呼叫前狀態要已經是 revealed；任何一步出錯就退回 open 並把例外丟出去。"""
        try:
            rows = await stances.get_stances(decision.id)
            names = await self._display_names(guild, named_user_ids(rows))
            target = await self._reveal_channel(decision, fallback_channel)
            await target.send(embed=reveal_ui.build_reveal_embed(decision, rows, names),
                              allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            await decisions.set_status(decision.id, decisions.STATUS_OPEN)
            raise
        return rows

    @app_commands.command(name="decide", description="發起一個需要大家表態的決定（會跳出表單）")
    @app_commands.guild_only()
    async def decide(self, interaction: discord.Interaction):
        if isinstance(interaction.channel, discord.Thread):
            await interaction.response.send_message("請在一般文字頻道使用 `/decide`，討論串裡不能再開討論串。",
                                                    ephemeral=True)
            return
        await interaction.response.send_modal(DecideModal())

    @app_commands.command(name="reveal", description="揭曉所有人的表態（限提議者）")
    @app_commands.describe(decision_id="決定編號（# 後面的數字）")
    @app_commands.guild_only()
    async def reveal(self, interaction: discord.Interaction, decision_id: int):
        decision = await decisions.get_decision(decision_id)
        error = reveal_error(decision, interaction.user.id)
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return

        # 先 defer 再改狀態：defer 失敗（例如超過 3 秒）時狀態還沒動，決定不會卡在 revealed
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            rows = await self._reveal(decision, interaction.guild, interaction.channel)
        except Exception:
            # 揭曉沒完成（查資料、查名字、找頻道、發訊息任一步出錯）已退回 open，提議者可以再試一次
            log.exception("決定 #%s 揭曉失敗", decision.id)
            await interaction.followup.send("揭曉失敗，狀態已還原，請稍後再試。", ephemeral=True)
            return
        await interaction.followup.send(f"決定 #{decision.id} 已揭曉，之後不能再表態。", ephemeral=True)

        # AI 整理失敗不影響揭曉（C 會記 failed；這裡再兜底，避免例外冒到指令層）
        try:
            await summarizer.run_summary_flow(self.bot, decision, rows)
        except Exception:
            log.exception("決定 #%s 的 AI 整理流程失敗", decision.id)
            await interaction.followup.send("AI 整理沒有完成，揭曉結果不受影響。", ephemeral=True)

    async def _display_names(self, guild: discord.Guild, user_ids: list[int]) -> dict[int, str]:
        # bot 沒開 members intent，快取裡通常沒有成員，查不到就用 API 抓；離開伺服器的人退回 mention
        names = {}
        for uid in user_ids:
            member = guild.get_member(uid)
            if member is None:
                try:
                    member = await guild.fetch_member(uid)
                except discord.HTTPException:
                    member = None
            names[uid] = member.display_name if member else f"<@{uid}>"
        return names

    async def _reveal_channel(self, decision: Decision, fallback_channel):
        # 揭曉發在該決定的討論串；沒有討論串（開串失敗的備援情況）就發在備援頻道（/reveal 是執行指令的頻道）
        if decision.thread_id:
            channel = self.bot.get_channel(decision.thread_id)
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(decision.thread_id)
                except discord.HTTPException:
                    channel = None
            if channel is not None:
                return channel
        return fallback_channel
            result = await reveal_decision(self.bot, decision)
        except Exception:
            # reveal_decision 已經退回 open，提議者可以再試一次
            log.exception("決定 #%s 揭曉失敗", decision.id)
            await interaction.followup.send("揭曉失敗，狀態已還原，請稍後再試。", ephemeral=True)
            return
        done = f"決定 #{decision.id} 已揭曉，之後不能再表態。"
        if result.points is None:
            done += "\nAI 整理沒有完成，揭曉結果改顯示「AI 整理暫時無法使用」，成員仍可按「看表決紀錄」看原文。"
        elif result.points == [] and result.had_concerns:
            done += "\nAI 判斷這些保留／反對理由沒有具體顧慮，所以沒有整理出重點；成員可按「看表決紀錄」看原文。"
        await interaction.followup.send(done, ephemeral=True)

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type is not discord.InteractionType.component:
            return
        custom_id = (interaction.data or {}).get("custom_id", "")
        if custom_id.startswith(STANCE_BUTTON_PREFIX):
            await handle_stance_click(interaction, int(custom_id[len(STANCE_BUTTON_PREFIX):]))
        elif custom_id.startswith(RECORD_BUTTON_PREFIX):
            await handle_record_click(interaction, int(custom_id[len(RECORD_BUTTON_PREFIX):]))


async def setup(bot: commands.Bot):
    await bot.add_cog(DecideCog(bot))
