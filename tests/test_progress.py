from datetime import datetime, timezone

from teamsync.db import decisions, stances
from teamsync.db.connection import init_db
from teamsync.models import Decision, Option, Stance, StanceType
from teamsync.ui.progress import MAX_LISTED, build_progress_text, refresh_progress


def make_decision() -> Decision:
    return Decision(id=1, proposer_id=99, question="期末要做到什麼程度？",
                    deadline=datetime.now(timezone.utc), status="open",
                    options=[Option(11, "A", "過關就好"), Option(12, "B", "可以 demo")])


def test_no_responders():
    assert build_progress_text(make_decision(), []) == "已表態 0 人"


def test_lists_count_and_names_in_order():
    text = build_progress_text(make_decision(), ["<@1>", "<@2>"])
    assert text == "已表態 2 人：<@1> <@2>"


def test_long_list_is_truncated_but_count_stays_true():
    names = [f"<@{i}>" for i in range(MAX_LISTED + 5)]
    text = build_progress_text(make_decision(), names)
    assert f"共 {MAX_LISTED + 5} 人" in text
    assert f"<@{MAX_LISTED - 1}>" in text
    assert f"<@{MAX_LISTED}>" not in text
    assert len(text) < 2000


def test_exactly_at_limit_is_not_truncated():
    names = [f"<@{i}>" for i in range(MAX_LISTED)]
    text = build_progress_text(make_decision(), names)
    assert "…" not in text
    assert text.startswith(f"已表態 {MAX_LISTED} 人：")


# ---------- refresh_progress ----------

class FakeMessage:
    def __init__(self, content: str):
        self.content = content
        self.edit_kwargs = None

    async def edit(self, **kwargs):
        self.edit_kwargs = kwargs
        self.content = kwargs["content"]


class FakeChannel:
    def __init__(self, message: FakeMessage):
        self.message = message
        self.asked_for = None

    async def fetch_message(self, message_id):
        self.asked_for = message_id
        return self.message


class FakeBot:
    """get_channel 命中快取時不該再呼叫 fetch_channel；cached=False 時模擬快取沒有。"""

    def __init__(self, channel: FakeChannel, cached: bool = True):
        self.channel, self.cached = channel, cached
        self.fetched = []

    def get_channel(self, channel_id):
        return self.channel if self.cached else None

    async def fetch_channel(self, channel_id):
        self.fetched.append(channel_id)
        return self.channel


async def make_posted_decision(tmp_path, *, thread_id, message_id=555):
    await init_db(str(tmp_path / "test.db"))
    d = await decisions.create_decision(1, 2, 3, "Q", ["x", "y"], datetime.now(timezone.utc))
    await decisions.set_message(d.id, thread_id, message_id)
    return await decisions.get_decision(d.id), d.options[0].id


async def test_refresh_edits_thread_message_with_current_responders(tmp_path):
    d, opt = await make_posted_decision(tmp_path, thread_id=777)
    await stances.save_stances(d.id, 10, [Stance(10, opt, StanceType.SUPPORT)])
    await stances.save_stances(d.id, 20, [Stance(20, opt, StanceType.OPPOSE, "不同意")])
    msg = FakeMessage("已表態 0 人")
    channel = FakeChannel(msg)

    await refresh_progress(FakeBot(channel), d)

    assert channel.asked_for == 555
    assert msg.content == "已表態 2 人：<@10> <@20>"
    assert "view" not in msg.edit_kwargs  # 不碰按鈕
    assert msg.edit_kwargs["allowed_mentions"].users is False  # 不真的 ping 人


async def test_refresh_never_leaks_stance_content(tmp_path):
    d, opt = await make_posted_decision(tmp_path, thread_id=777)
    await stances.save_stances(d.id, 10, [Stance(10, opt, StanceType.OPPOSE, "秘密理由")])
    msg = FakeMessage("")

    await refresh_progress(FakeBot(FakeChannel(msg)), d)

    assert "秘密理由" not in msg.content
    assert "oppose" not in msg.content.lower()


async def test_refresh_keeps_summary_when_button_lives_in_channel_message(tmp_path):
    d, opt = await make_posted_decision(tmp_path, thread_id=None)
    await stances.save_stances(d.id, 10, [Stance(10, opt, StanceType.SUPPORT)])
    msg = FakeMessage("**決定 #1：Q**\nA. x\nB. y\n\n已表態 0 人")

    await refresh_progress(FakeBot(FakeChannel(msg)), d)

    assert msg.content == "**決定 #1：Q**\nA. x\nB. y\n\n已表態 1 人：<@10>"


async def test_refresh_falls_back_to_fetch_channel_when_not_cached(tmp_path):
    d, opt = await make_posted_decision(tmp_path, thread_id=777)
    await stances.save_stances(d.id, 10, [Stance(10, opt, StanceType.SUPPORT)])
    bot = FakeBot(FakeChannel(FakeMessage("")), cached=False)

    await refresh_progress(bot, d)

    assert bot.fetched == [777]


async def test_refresh_does_nothing_before_first_message_exists(tmp_path):
    await init_db(str(tmp_path / "test.db"))
    d = await decisions.create_decision(1, 2, 3, "Q", ["x", "y"], datetime.now(timezone.utc))
    channel = FakeChannel(FakeMessage(""))

    await refresh_progress(FakeBot(channel), d)  # message_id 還是 None，不該出錯

    assert channel.asked_for is None


async def test_concurrent_refreshes_are_serialized(tmp_path):
    """兩次 refresh 同時跑時要排隊；最後寫上去的一定是最新的名單。"""
    import asyncio

    from teamsync.ui import progress

    d, opt = await make_posted_decision(tmp_path, thread_id=777)
    await stances.save_stances(d.id, 10, [Stance(10, opt, StanceType.SUPPORT)])

    active, max_active = 0, 0

    class SlowMessage(FakeMessage):
        async def edit(self, **kwargs):
            nonlocal active, max_active
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.01)
            await super().edit(**kwargs)
            active -= 1

    msg = SlowMessage("已表態 0 人")
    bot = FakeBot(FakeChannel(msg))

    first = asyncio.create_task(refresh_progress(bot, d))
    await asyncio.sleep(0)                      # 讓第一次 refresh 先讀到舊名單
    await stances.save_stances(d.id, 20, [Stance(20, opt, StanceType.SUPPORT)])
    await asyncio.gather(first, refresh_progress(bot, d))

    assert max_active == 1
    assert msg.content == "已表態 2 人：<@10> <@20>"
    assert progress._refresh_locks == {}        # 用完的鎖會清掉
