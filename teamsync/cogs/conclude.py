import io
import logging

import discord
from discord import app_commands
from discord.ext import commands

from teamsync.db import conclusions, decisions, stances, summaries
from teamsync.models import Decision
from teamsync.records.decision_record import as_code_block, fits_in_message, render_record

FINAL_DECISION_MAX_LEN = 500
RESOLUTION_MAX_LEN = 800

log = logging.getLogger(__name__)


def conclude_error(decision: Decision | None, user_id: int) -> str | None:
    """能不能下結論；不能就回傳要給使用者看的原因，可以就回傳 None。"""
    if decision is None:
        return "找不到這個決定，請確認編號。"
    if user_id != decision.proposer_id:
        return "只有提議者可以下結論。"
    if decision.status == decisions.STATUS_OPEN:
        return f"這個決定還沒揭曉，請先用 `/reveal {decision.id}` 揭曉。"
    if decision.status == decisions.STATUS_CONCLUDED:
        return "這個決定已經下過結論了。"
    return None


class ConcludeModal(discord.ui.Modal, title="下結論"):
    final_decision = discord.ui.TextInput(
        label="最終決定", style=discord.TextStyle.paragraph, max_length=FINAL_DECISION_MAX_LEN,
        placeholder="例如：採用選項 B，但先做最小版本")
    resolution = discord.ui.TextInput(
        label="保留意見怎麼處理", style=discord.TextStyle.paragraph, max_length=RESOLUTION_MAX_LEN,
        required=False, placeholder="例如：A 提的測試風險，排進下週 issue #12")

    def __init__(self, bot: commands.Bot, decision_id: int):
        super().__init__()
        self.bot = bot
        self.decision_id = decision_id

    async def on_submit(self, interaction: discord.Interaction):
        # 表單開著的期間狀態可能變了（已有人下過結論），存檔前重新檢查
        decision = await decisions.get_decision(self.decision_id)
        error = conclude_error(decision, interaction.user.id)
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return
        if not self.final_decision.value.strip():
            await interaction.response.send_message("最終決定不能空白，請重新輸入 `/conclude`。", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        await conclusions.save_conclusion(decision.id, self.final_decision.value, self.resolution.value)
        await decisions.set_status(decision.id, decisions.STATUS_CONCLUDED)

        rows = await stances.get_stances(decision.id)
        points = await summaries.get_published_points(decision.id)
        record = render_record(decision, rows, points, self.final_decision.value, self.resolution.value)
        try:
            await self._post(decision, interaction, record)
        except Exception:
            # 結論已存好；只是貼不出去，不要讓提議者以為沒存
            log.exception("決定 #%s 的紀錄貼出失敗", decision.id)
            await interaction.followup.send(
                "結論已儲存，但貼出紀錄失敗（bot 可能缺發言權限）。紀錄如下，請自行貼進 DECISIONS.md：\n"
                + as_code_block(record)[:1900], ephemeral=True)
            return
        await interaction.followup.send(f"決定 #{decision.id} 的結論已記錄，紀錄已貼在討論串。", ephemeral=True)

    async def _post(self, decision: Decision, interaction: discord.Interaction, record: str) -> None:
        target = await self._target_channel(decision, interaction)
        message = f"決定 #{decision.id} 已有結論，可貼進 DECISIONS.md：\n{as_code_block(record)}"
        if fits_in_message(message):
            await target.send(message, allowed_mentions=discord.AllowedMentions.none())
        else:
            await self._send_file(target, decision, record)

    @staticmethod
    async def _send_file(target, decision: Decision, record: str) -> None:
        file = discord.File(io.BytesIO(record.encode("utf-8")), filename=f"decision-{decision.id}.md")
        await target.send(f"決定 #{decision.id} 已有結論，紀錄太長，改用檔案附上：", file=file,
                          allowed_mentions=discord.AllowedMentions.none())

    async def _target_channel(self, decision: Decision, interaction: discord.Interaction):
        # 貼在該決定的討論串；沒有討論串（開串失敗的備援情況）就貼在執行指令的頻道
        if decision.thread_id:
            channel = self.bot.get_channel(decision.thread_id)
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(decision.thread_id)
                except discord.HTTPException:
                    channel = None
            if channel is not None:
                return channel
        return interaction.channel


class ConcludeCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="conclude", description="揭曉後下結論，產生可貼進 DECISIONS.md 的紀錄（限提議者）")
    @app_commands.describe(decision_id="決定編號（# 後面的數字）")
    @app_commands.guild_only()
    async def conclude(self, interaction: discord.Interaction, decision_id: int):
        decision = await decisions.get_decision(decision_id)
        error = conclude_error(decision, interaction.user.id)
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return
        await interaction.response.send_modal(ConcludeModal(self.bot, decision_id))


async def setup(bot: commands.Bot):
    await bot.add_cog(ConcludeCog(bot))
