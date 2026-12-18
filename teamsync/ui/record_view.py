"""揭曉訊息上的「看表決紀錄」按鈕：按下後把完整表決紀錄（理由原文）私訊給點擊的人。

表決紀錄的內容由 ui/reveal.py 的 build_record_embeds() 產生；這裡只負責按鈕、權限檢查、查名字與私訊。
"""

from __future__ import annotations

import logging

import discord

from teamsync.db.decisions import STATUS_CONCLUDED, STATUS_REVEALED, get_decision
from teamsync.db.stances import get_stances
from teamsync.models import Stance
from teamsync.ui import reveal as reveal_ui

# custom_id 格式為 "record:<decision_id>"，由 decide.py 的 on_interaction 接手；
# 不能和 "stance:"、"sform:" 撞前綴
RECORD_BUTTON_PREFIX = "record:"
RECORD_BUTTON_LABEL = "看表決紀錄"
# 只有真的揭曉過的決定能看原文。不用 is_open()：它判斷的是「還能不能表態」，
# 會看期限，到期但還沒揭曉（自動揭曉沒跑到或失敗）時也是 False，用它會提早洩漏原文
VIEWABLE_STATUSES = (STATUS_REVEALED, STATUS_CONCLUDED)

NOT_FOUND_MESSAGE = "找不到這個決定。"
NOT_REVEALED_MESSAGE = "這個決定還沒揭曉，揭曉後才能看表決紀錄。"
SENT_MESSAGE = "已把決定 #{id} 的表決紀錄私訊給你。"
DM_FAILED_MESSAGE = "無法私訊給你，請到「隱私設定」允許伺服器成員私訊後再按一次。"

log = logging.getLogger(__name__)


def make_record_view(decision_id: int) -> discord.ui.View:
    """揭曉訊息上的「看表決紀錄」按鈕。

    timeout=None 加上固定 custom_id，bot 重啟後按鈕仍可用（和「表態」按鈕同一套做法）。
    """
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label=RECORD_BUTTON_LABEL, style=discord.ButtonStyle.secondary,
                                    custom_id=f"{RECORD_BUTTON_PREFIX}{decision_id}"))
    return view


def named_user_ids(rows: list[Stance]) -> list[int]:
    """只有選擇具名的人需要查名字；匿名表態的使用者 ID 不會被拿去查，也不會傳給顯示函式。"""
    return sorted({s.user_id for s in rows if not s.anonymous})


async def display_names(guild: discord.Guild | None, user_ids: list[int]) -> dict[int, str]:
    # bot 沒開 members intent，快取裡通常沒有成員，查不到就用 API 抓；離開伺服器的人退回 mention
    names = {}
    for uid in user_ids:
        member = guild.get_member(uid) if guild else None
        if member is None and guild is not None:
            try:
                member = await guild.fetch_member(uid)
            except discord.HTTPException:
                member = None
        names[uid] = member.display_name if member else f"<@{uid}>"
    return names


async def handle_record_click(interaction: discord.Interaction, decision_id: int) -> None:
    """按下「看表決紀錄」：確認已揭曉 → 讀表態、查具名者名字 → 私訊表決紀錄。"""
    decision = await get_decision(decision_id)
    if decision is None:
        await interaction.response.send_message(NOT_FOUND_MESSAGE, ephemeral=True)
        return
    if decision.status not in VIEWABLE_STATUSES:
        await interaction.response.send_message(NOT_REVEALED_MESSAGE, ephemeral=True)
        return

    # 查名字加上可能分好幾則私訊，可能超過 Discord 的 3 秒回應期限，先 defer
    await interaction.response.defer(ephemeral=True, thinking=True)
    rows = await get_stances(decision.id)
    names = await display_names(interaction.guild, named_user_ids(rows))
    embeds = reveal_ui.build_record_embeds(decision, rows, names)
    try:
        # 一則訊息裡所有 embed 加起來也有 6000 字上限，所以一個 embed 發一則
        for embed in embeds:
            await interaction.user.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.Forbidden:
        await interaction.followup.send(DM_FAILED_MESSAGE, ephemeral=True)
        return
    except discord.HTTPException:
        log.exception("決定 #%s 的表決紀錄私訊失敗", decision.id)
        await interaction.followup.send("表決紀錄發送失敗，請稍後再試。", ephemeral=True)
        return
    await interaction.followup.send(SENT_MESSAGE.format(id=decision.id), ephemeral=True)
