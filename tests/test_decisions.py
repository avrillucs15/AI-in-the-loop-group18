from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from teamsync.ai import summarizer
from teamsync.cogs import decide as decide_cog
from teamsync.cogs.decide import (
    DEFAULT_DEADLINE, THREAD_NAME_MAX_LEN, DecideCog, format_decision, named_user_ids, parse_deadline,
    parse_options, parse_question, reveal_error, thread_name,
)
from teamsync.db import decisions, stances
from teamsync.db.connection import connect, init_db
from teamsync.models import Stance, StanceType

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)  # 台灣時間 11/24 20:00


@pytest.fixture
async def decision(tmp_path):
    await init_db(str(tmp_path / "test.db"))
    # 期限要用真正的「現在」算：is_open() 會拿它跟現在時間比
    return await decisions.create_decision(1, 2, 3, "期末要做到什麼程度？", ["過關就好", "可以 demo"],
                                           datetime.now(timezone.utc) + DEFAULT_DEADLINE)


# ---------- db/decisions.py ----------

async def test_get_by_message_finds_decision_after_set_message(decision):
    await decisions.set_message(decision.id, 100, 200)
    found = await decisions.get_by_message(200)
    assert found is not None
    assert found.id == decision.id
    assert (found.thread_id, found.message_id) == (100, 200)
    assert [o.text for o in found.options] == ["過關就好", "可以 demo"]


async def test_get_by_message_returns_none_for_unknown_message(decision):
    await decisions.set_message(decision.id, 100, 200)
    assert await decisions.get_by_message(999) is None


async def test_set_status_moves_decision_out_of_open(decision):
    assert decisions.is_open(decision)
    await decisions.set_status(decision.id, decisions.STATUS_REVEALED)
    reloaded = await decisions.get_decision(decision.id)
    assert reloaded.status == "revealed"
    assert not decisions.is_open(reloaded)


def test_is_open_is_false_once_deadline_has_passed(decision):
    assert decisions.is_open(decision, decision.deadline - timedelta(seconds=1))
    assert not decisions.is_open(decision, decision.deadline)
    assert not decisions.is_open(decision, decision.deadline + timedelta(hours=1))


async def test_list_expired_returns_only_open_decisions_past_deadline(decision):
    later = decision.deadline + timedelta(minutes=1)
    assert await decisions.list_expired(decision.deadline - timedelta(minutes=1)) == []
    assert [d.id for d in await decisions.list_expired(later)] == [decision.id]
    await decisions.set_status(decision.id, decisions.STATUS_REVEALED)
    assert await decisions.list_expired(later) == []


async def test_claim_reveal_succeeds_only_once(decision):
    assert await decisions.claim_reveal(decision.id) is True
    assert (await decisions.get_decision(decision.id)).status == "revealed"
    assert await decisions.claim_reveal(decision.id) is False


async def test_set_status_rejects_unknown_status(decision):
    with pytest.raises(ValueError):
        await decisions.set_status(decision.id, "closed")
    assert (await decisions.get_decision(decision.id)).status == "open"


# ---------- /decide 的輸入驗證 ----------

def test_parse_question_strips_and_rejects_blank():
    assert parse_question("  要不要改用 FastAPI？ ") == "要不要改用 FastAPI？"
    with pytest.raises(ValueError):
        parse_question("   ")


def test_parse_options_skips_empty_optional_field():
    assert parse_options([" 過關就好 ", "可以 demo", ""]) == ["過關就好", "可以 demo"]
    assert parse_options(["A 案", "B 案", None]) == ["A 案", "B 案"]


@pytest.mark.parametrize("raw", [["只有一個", "", ""], ["", "  ", None], ["一樣", "一樣", ""],
                                 ["1", "2", "3", "4"]])
def test_parse_options_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_options(raw)


def test_parse_deadline_blank_means_24_hours_later():
    assert parse_deadline("", NOW) == NOW + DEFAULT_DEADLINE
    assert parse_deadline(None, NOW) == NOW + DEFAULT_DEADLINE


def test_parse_deadline_reads_taipei_time_and_returns_utc():
    deadline = parse_deadline("2026-11-25 18:00", NOW)
    assert deadline == datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
    assert deadline.utcoffset() == timedelta(0)


@pytest.mark.parametrize("raw", ["明天", "2026/11/25 18:00", "2026-11-25", "2026-11-24 20:00",
                                 "2026-11-20 09:00"])
def test_parse_deadline_rejects_bad_format_or_past(raw):
    # 最後兩個：剛好等於現在、已經過去
    with pytest.raises(ValueError):
        parse_deadline(raw, NOW)


# ---------- 顯示文字 ----------

async def test_format_decision_shows_options_deadline_and_reveal_hint(decision):
    text = format_decision(decision)
    assert f"決定 #{decision.id}：期末要做到什麼程度？" in text
    assert "A. 過關就好" in text and "B. 可以 demo" in text
    assert f"<t:{int(decision.deadline.timestamp())}:F>" in text
    assert f"/reveal {decision.id}" in text
    assert "自動揭曉" in text


async def test_thread_name_is_truncated_to_discord_limit(decision):
    decision.question = "很長" * 100
    assert len(thread_name(decision)) == THREAD_NAME_MAX_LEN
    assert thread_name(decision).startswith(f"#{decision.id} ")


# ---------- /reveal 的判斷（純函式） ----------

async def test_reveal_error_allows_only_proposer_on_open_decision(decision):
    assert reveal_error(decision, 3) is None
    assert reveal_error(None, 3) == "找不到這個決定。"
    assert reveal_error(decision, 99) == "只有提議者可以揭曉。"
    decision.status = decisions.STATUS_REVEALED
    assert reveal_error(decision, 3) == "這個決定已經揭曉過了。"
    decision.status = decisions.STATUS_CONCLUDED
    assert reveal_error(decision, 3) is not None


def test_named_user_ids_excludes_anonymous_stances():
    rows = [Stance(10, 1, StanceType.SUPPORT, anonymous=True),
            Stance(11, 1, StanceType.OPPOSE, "太趕", anonymous=False),
            Stance(11, 2, StanceType.SUPPORT, anonymous=False)]
    assert named_user_ids(rows) == [11]


# ---------- /reveal 整條流程（用假的 Discord 物件） ----------

PROPOSER = 3


def fake_interaction(user_id: int):
    guild = SimpleNamespace(get_member=lambda uid: None,
                            fetch_member=AsyncMock(side_effect=lambda uid: SimpleNamespace(display_name=f"user{uid}")))
    return SimpleNamespace(user=SimpleNamespace(id=user_id), guild=guild, channel=SimpleNamespace(send=AsyncMock()),
                           response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock()),
                           followup=SimpleNamespace(send=AsyncMock()))


@pytest.fixture
async def revealable(decision, monkeypatch):
    """一個有討論串、兩人表態（10 匿名、11 具名）的決定，並把 B、C 的函式換成可觀察的假函式。"""
    await decisions.set_message(decision.id, 500, 600)
    opt_a = decision.options[0].id
    await stances.save_stances(decision.id, 10, [Stance(10, opt_a, StanceType.SUPPORT)])
    await stances.save_stances(decision.id, 11, [Stance(11, opt_a, StanceType.OPPOSE, "太趕", anonymous=False)])
    thread = SimpleNamespace(send=AsyncMock())
    bot = SimpleNamespace(get_channel=lambda cid: thread if cid == 500 else None, fetch_channel=AsyncMock())
    embed = discord.Embed(title="揭曉")
    build = MagicMock(return_value=embed)
    flow = AsyncMock()
    monkeypatch.setattr(decide_cog.reveal_ui, "build_reveal_embed", build)
    monkeypatch.setattr(summarizer, "run_summary_flow", flow)
    return SimpleNamespace(decision=decision, cog=DecideCog(bot), bot=bot, thread=thread, embed=embed,
                           build=build, flow=flow)


async def run_reveal(r, user_id=PROPOSER, interaction=None):
    interaction = interaction or fake_interaction(user_id)
    await DecideCog.reveal.callback(r.cog, interaction, r.decision.id)
    return interaction


async def test_reveal_posts_embed_to_thread_then_runs_ai_flow(revealable):
    r = revealable
    interaction = await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert r.thread.send.call_args.kwargs["embed"] is r.embed
    shown_decision, rows, names = r.build.call_args.args
    assert shown_decision.status == "revealed" and len(rows) == 2
    assert names == {11: "user11"}                      # 匿名的 10 不會被查名字
    interaction.guild.fetch_member.assert_awaited_once_with(11)
    r.flow.assert_awaited_once()
    assert r.flow.call_args.args[0] is r.bot


async def test_reveal_rejects_non_proposer_without_changing_status(revealable):
    r = revealable
    interaction = await run_reveal(r, user_id=99)

    interaction.response.send_message.assert_awaited_once_with("只有提議者可以揭曉。", ephemeral=True)
    assert (await decisions.get_decision(r.decision.id)).status == "open"
    r.thread.send.assert_not_awaited()
    r.flow.assert_not_awaited()


async def test_reveal_twice_is_rejected(revealable):
    r = revealable
    await run_reveal(r)
    second = await run_reveal(r)

    second.response.send_message.assert_awaited_once_with("這個決定已經揭曉過了。", ephemeral=True)
    assert r.thread.send.await_count == 1


async def test_ai_failure_does_not_undo_reveal(revealable):
    r = revealable
    r.flow.side_effect = summarizer.SummarizerError("API down")
    interaction = await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert "AI 整理沒有完成" in interaction.followup.send.call_args.args[0]


async def test_failed_reveal_message_restores_open_status(revealable):
    r = revealable
    r.thread.send.side_effect = discord.HTTPException(MagicMock(status=403, reason="Forbidden"), "no access")
    interaction = await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    assert "狀態已還原" in interaction.followup.send.call_args.args[0]
    r.flow.assert_not_awaited()


async def test_reveal_without_thread_posts_in_current_channel(revealable):
    r = revealable
    await decisions.set_message(r.decision.id, None, 600)   # /decide 開串失敗的備援情況
    interaction = await run_reveal(r)

    interaction.channel.send.assert_awaited_once()
    r.thread.send.assert_not_awaited()


async def test_failed_defer_leaves_decision_open(revealable):
    # review #1：defer 失敗時狀態不能已經是 revealed，否則決定會卡住
    r = revealable
    interaction = fake_interaction(PROPOSER)
    interaction.response.defer.side_effect = discord.NotFound(MagicMock(status=404, reason="Not Found"),
                                                              "Unknown interaction")
    with pytest.raises(discord.NotFound):
        await run_reveal(r, interaction=interaction)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    r.thread.send.assert_not_awaited()


async def test_non_http_error_before_sending_restores_open_status(revealable):
    # review #2：查名字等步驟丟出非 HTTPException 的錯誤，也要退回 open 並提示提議者
    r = revealable
    interaction = fake_interaction(PROPOSER)
    interaction.guild.fetch_member.side_effect = RuntimeError("boom")
    await run_reveal(r, interaction=interaction)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    assert "狀態已還原" in interaction.followup.send.call_args.args[0]
    r.thread.send.assert_not_awaited()
    r.flow.assert_not_awaited()


# ---------- 期限到自動揭曉 ----------

@pytest.fixture
async def expired(revealable):
    """revealable 的決定，期限已過；頻道有 guild，供自動揭曉查名字。"""
    r = revealable
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    async with connect() as db:
        await db.execute("UPDATE decisions SET deadline = ? WHERE id = ?", (past.isoformat(), r.decision.id))
        await db.commit()
    r.decision = await decisions.get_decision(r.decision.id)
    guild = SimpleNamespace(get_member=lambda uid: None,
                            fetch_member=AsyncMock(side_effect=lambda uid: SimpleNamespace(display_name=f"user{uid}")))
    channel = SimpleNamespace(guild=guild, send=AsyncMock())
    r.thread.guild = guild
    r.parent = channel
    r.bot.get_channel = lambda cid: {500: r.thread, 2: channel}.get(cid)
    return r


async def test_check_deadlines_reveals_expired_decision_and_runs_ai_flow(expired):
    r = expired
    await r.cog.check_deadlines.coro(r.cog)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert r.thread.send.call_args.kwargs["embed"] is r.embed
    shown_decision, rows, names = r.build.call_args.args
    assert shown_decision.status == "revealed" and len(rows) == 2
    assert names == {11: "user11"}
    r.flow.assert_awaited_once()
    assert r.flow.call_args.args[0] is r.bot


async def test_check_deadlines_ignores_decision_before_deadline(revealable):
    r = revealable          # 期限是 24 小時後
    await r.cog.check_deadlines.coro(r.cog)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    r.thread.send.assert_not_awaited()
    r.flow.assert_not_awaited()


async def test_check_deadlines_does_not_reveal_twice(expired):
    r = expired
    await r.cog.check_deadlines.coro(r.cog)
    await r.cog.check_deadlines.coro(r.cog)

    assert r.thread.send.await_count == 1
    assert r.flow.await_count == 1


async def test_auto_reveal_skips_decision_already_revealed_by_proposer(expired):
    # 提議者用 /reveal 先搶到狀態：自動揭曉拿到的是舊的 open 資料，也不能再揭曉一次
    r = expired
    await decisions.set_status(r.decision.id, decisions.STATUS_REVEALED)
    await r.cog._auto_reveal(r.decision)

    r.thread.send.assert_not_awaited()
    r.flow.assert_not_awaited()


async def test_auto_reveal_failure_restores_open_and_stops_after_max_attempts(expired):
    r = expired
    r.thread.send.side_effect = discord.HTTPException(MagicMock(status=403, reason="Forbidden"), "no access")
    for _ in range(decide_cog.MAX_AUTO_REVEAL_ATTEMPTS + 2):
        await r.cog.check_deadlines.coro(r.cog)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    assert r.thread.send.await_count == decide_cog.MAX_AUTO_REVEAL_ATTEMPTS
    r.flow.assert_not_awaited()


async def test_auto_reveal_ai_failure_does_not_undo_reveal(expired):
    r = expired
    r.flow.side_effect = summarizer.SummarizerError("API down")
    await r.cog.check_deadlines.coro(r.cog)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()


async def test_auto_reveal_without_thread_posts_in_parent_channel(expired):
    r = expired
    await decisions.set_message(r.decision.id, None, 600)   # 開串失敗的備援情況
    await r.cog.check_deadlines.coro(r.cog)

    r.parent.send.assert_awaited_once()
    r.thread.send.assert_not_awaited()
