import asyncio

import discord

from teamsync.db.stances import get_responder_ids
from teamsync.models import Decision

# 名單太長會超過 Discord 單則訊息 2000 字上限，超過這個人數就只列前面幾位
MAX_LISTED = 20

# 每個決定一把鎖：兩人幾乎同時送出時，「讀名單 → 改訊息」要排隊，
# 否則較晚完成的 edit 可能帶著較舊的名單，把較新的人數蓋掉
# 值是 [鎖, 正在使用的人數]；人數歸零就移除，字典不會隨決定數量一直長大
_refresh_locks: dict[int, list] = {}


def build_progress_text(decision: Decision, responder_names: list[str]) -> str:
    """討論串首則訊息上的表態人數，只顯示誰表態過，不顯示表態內容。

    responder_names 由呼叫端決定長相（例如 "<@123>" 的提及格式），這裡只負責排版。
    """
    count = len(responder_names)
    if count == 0:
        return "已表態 0 人"
    listed = " ".join(responder_names[:MAX_LISTED])
    if count > MAX_LISTED:
        listed += f" …等共 {count} 人"
    return f"已表態 {count} 人：{listed}"


async def refresh_progress(bot, decision: Decision) -> None:
    """B 存完表態後呼叫：重新算已表態的人，改寫首則訊息上的表態人數。

    首則訊息通常在討論串裡，整則內容就是表態人數；開不了討論串時按鈕放在頻道訊息上
    （內容是「決定摘要 + 空行 + 表態人數」），這時只換掉最後一段。
    """
    if decision.message_id is None:
        return  # 首則訊息還沒發出去（set_message 之前）
    entry = _refresh_locks.setdefault(decision.id, [asyncio.Lock(), 0])
    entry[1] += 1
    try:
        async with entry[0]:
            await _refresh_progress_locked(bot, decision)
    finally:
        entry[1] -= 1
        if entry[1] == 0:
            del _refresh_locks[decision.id]


async def _refresh_progress_locked(bot, decision: Decision) -> None:
    ids = await get_responder_ids(decision.id)
    progress = build_progress_text(decision, [f"<@{uid}>" for uid in ids])

    in_thread = decision.thread_id is not None
    channel_id = decision.thread_id if in_thread else decision.channel_id
    channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    message = await channel.fetch_message(decision.message_id)

    if in_thread:
        content = progress
    else:
        head = message.content.rpartition("\n\n")[0]
        content = f"{head}\n\n{progress}" if head else progress
    # 只改內容；不傳 view，Discord 會保留原本的「表態」按鈕。名單只是顯示，不要真的提及
    await message.edit(content=content, allowed_mentions=discord.AllowedMentions.none())
