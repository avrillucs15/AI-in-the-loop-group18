import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from teamsync.ai import summarizer
from teamsync.cogs import decide as decide_cog
from teamsync.cogs.decide import (
    DEFAULT_DEADLINE, THREAD_NAME_MAX_LEN, DecideCog, format_decision, parse_deadline,
    parse_options, parse_question, reveal_decision, reveal_error, thread_name,
)
from teamsync.db import decisions, stances, summaries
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
    """一個有討論串、兩人表態（10 匿名、11 具名）的決定，並把 B 的卡片與 C 的 AI 呼叫換成可觀察的假函式。"""
    await decisions.set_message(decision.id, 500, 600)
    opt_a = decision.options[0].id
    await stances.save_stances(decision.id, 10, [Stance(10, opt_a, StanceType.SUPPORT)])
    await stances.save_stances(decision.id, 11, [Stance(11, opt_a, StanceType.OPPOSE, "太趕", anonymous=False)])
    thread = SimpleNamespace(send=AsyncMock())
    channel = SimpleNamespace(send=AsyncMock())         # 發起決定的頻道（decision.channel_id == 2）
    by_id = {500: thread, decision.channel_id: channel}
    bot = SimpleNamespace(get_channel=by_id.get, fetch_channel=AsyncMock())
    embed = discord.Embed(title="揭曉")
    build = MagicMock(return_value=embed)
    flow = AsyncMock(return_value=["時程可能太趕"])   # 取代真的 Anthropic 呼叫
    monkeypatch.setattr(decide_cog.reveal_ui, "build_reveal_embed", build)
    monkeypatch.setattr(summarizer, "summarize", flow)
    return SimpleNamespace(decision=decision, cog=DecideCog(bot), bot=bot, thread=thread, channel=channel, embed=embed,
                           build=build, flow=flow)


async def run_reveal(r, user_id=PROPOSER, interaction=None):
    interaction = interaction or fake_interaction(user_id)
    await DecideCog.reveal.callback(r.cog, interaction, r.decision.id)
    return interaction


async def test_reveal_posts_counts_and_ai_points_to_thread(revealable):
    r = revealable
    interaction = await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert r.thread.send.call_args.kwargs["embed"] is r.embed
    shown_decision, rows, points = r.build.call_args.args   # 揭曉結果是人數 + AI 整理，不傳名字
    assert shown_decision.status == "revealed" and len(rows) == 2
    assert points == ["時程可能太趕"]
    interaction.guild.fetch_member.assert_not_awaited()  # 揭曉時不查任何人的名字
    [concern] = r.flow.call_args.args[2]                 # 只有 11 的反對理由送給 AI
    assert concern.reason == "太趕"
    # /conclude 用 get_published_points() 讀 AI 重點，揭曉後就要拿得到
    assert await summaries.get_published_points(r.decision.id) == ["時程可能太趕"]
    assert interaction.followup.send.call_args.args[0] == f"決定 #{r.decision.id} 已揭曉，之後不能再表態。"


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


async def failed_summary_count(decision_id: int) -> int:
    async with connect() as db:
        cur = await db.execute("SELECT COUNT(*) FROM ai_summaries WHERE decision_id = ? AND status = 'failed'",
                               (decision_id,))
        return (await cur.fetchone())[0]


@pytest.mark.parametrize("error", [summarizer.SummarizerError("API down"), RuntimeError("bug")])
async def test_ai_failure_does_not_undo_reveal(revealable, error):
    r = revealable
    r.flow.side_effect = error
    interaction = await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert r.build.call_args.args[2] is None             # 卡片顯示「AI 整理暫時無法使用」
    assert "AI 整理沒有完成" in interaction.followup.send.call_args.args[0]
    assert await summaries.get_published_points(r.decision.id) == []
    assert await failed_summary_count(r.decision.id) == 1


async def test_slow_ai_times_out_and_reveal_still_happens(revealable, monkeypatch):
    r = revealable
    monkeypatch.setattr(decide_cog, "SUMMARY_TIMEOUT_SECONDS", 0.01)

    async def slow(*args):
        await asyncio.sleep(1)
        return ["太慢了"]
    r.flow.side_effect = slow
    await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    assert r.build.call_args.args[2] is None


async def test_no_concerns_skips_ai_and_shows_empty_points(revealable):
    r = revealable
    await stances.save_stances(r.decision.id, 11, [Stance(11, r.decision.options[0].id, StanceType.SUPPORT,
                                                          anonymous=False)])
    interaction = await run_reveal(r)

    r.flow.assert_not_awaited()
    assert r.build.call_args.args[2] == []
    assert await failed_summary_count(r.decision.id) == 0
    done = interaction.followup.send.call_args.args[0]
    assert "AI 整理沒有完成" not in done and "沒有具體顧慮" not in done


async def test_ai_finding_no_concerns_is_not_a_failure(revealable):
    # #17：有保留／反對理由，但 AI 依 prompt 判斷沒有實質顧慮而回傳 []，不能當成失敗
    r = revealable
    r.flow.return_value = []
    interaction = await run_reveal(r)

    r.flow.assert_awaited_once()
    assert r.build.call_args.args[2] == []               # 卡片顯示「沒有需要整理的保留或反對意見」
    assert await failed_summary_count(r.decision.id) == 0
    assert await summaries.get_published_points(r.decision.id) == []   # 不發布空摘要
    done = interaction.followup.send.call_args.args[0]
    assert "AI 整理沒有完成" not in done
    assert "沒有具體顧慮" in done                         # 讓提議者知道是 AI 的判斷，不是沒人表態


async def test_failed_reveal_message_restores_open_status(revealable):
    r = revealable
    r.thread.send.side_effect = discord.HTTPException(MagicMock(status=403, reason="Forbidden"), "no access")
    interaction = await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    assert "狀態已還原" in interaction.followup.send.call_args.args[0]
    # 揭曉沒成功就不存 AI 重點，免得 /conclude 讀到沒公開過的內容
    assert await summaries.get_published_points(r.decision.id) == []


async def test_reveal_message_has_record_button(revealable):
    r = revealable
    await run_reveal(r)

    view = r.thread.send.call_args.kwargs["view"]
    assert view.timeout is None                          # bot 重啟後按鈕仍可用
    [button] = view.children
    assert button.label == "看表決紀錄"
    assert button.custom_id == f"record:{r.decision.id}"


async def test_reveal_without_thread_posts_in_decision_channel(revealable):
    r = revealable
    await decisions.set_message(r.decision.id, None, 600)   # /decide 開串失敗的備援情況
    interaction = await run_reveal(r)

    r.channel.send.assert_awaited_once()
    r.thread.send.assert_not_awaited()
    interaction.channel.send.assert_not_awaited()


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
    # review #2：讀資料等步驟丟出非 HTTPException 的錯誤，也要退回 open 並提示提議者
    r = revealable
    r.build.side_effect = RuntimeError("boom")
    interaction = await run_reveal(r)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    assert "狀態已還原" in interaction.followup.send.call_args.args[0]
    r.thread.send.assert_not_awaited()


# ---------- 期限到自動揭曉（和 /reveal 共用 reveal_decision） ----------

@pytest.fixture
async def expired(revealable):
    """revealable 的決定，期限已過。"""
    r = revealable
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    async with connect() as db:
        await db.execute("UPDATE decisions SET deadline = ? WHERE id = ?", (past.isoformat(), r.decision.id))
        await db.commit()
    r.decision = await decisions.get_decision(r.decision.id)
    return r


async def test_check_deadlines_reveals_expired_decision_with_ai_points_and_record_button(expired):
    r = expired
    await r.cog.check_deadlines.coro(r.cog)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert r.thread.send.call_args.kwargs["embed"] is r.embed
    assert r.thread.send.call_args.kwargs["view"] is not None          # 「看表決紀錄」按鈕
    shown_decision, rows, points = r.build.call_args.args              # 第三個參數是 AI 重點，不是名字
    assert shown_decision.status == "revealed" and len(rows) == 2
    assert points == ["時程可能太趕"]
    r.flow.assert_awaited_once()
    assert await summaries.get_published_points(r.decision.id) == ["時程可能太趕"]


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
    # 提議者用 /reveal 先搶到狀態：自動揭曉拿到的是舊的 open 資料，claim 搶不到，也不能再揭曉一次
    r = expired
    await decisions.set_status(r.decision.id, decisions.STATUS_REVEALED)
    await r.cog._auto_reveal(r.decision)

    r.thread.send.assert_not_awaited()
    r.flow.assert_not_awaited()
    assert (await decisions.get_decision(r.decision.id)).status == "revealed"   # 沒有被誤退回 open


async def test_auto_reveal_failure_restores_open_and_stops_after_max_attempts(expired):
    r = expired
    r.thread.send.side_effect = discord.HTTPException(MagicMock(status=403, reason="Forbidden"), "no access")
    r.bot.get_user = lambda uid: SimpleNamespace(send=AsyncMock())   # 放棄時會私訊提議者
    for _ in range(decide_cog.MAX_AUTO_REVEAL_ATTEMPTS + 2):
        await r.cog.check_deadlines.coro(r.cog)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    assert r.thread.send.await_count == decide_cog.MAX_AUTO_REVEAL_ATTEMPTS
    assert await summaries.get_published_points(r.decision.id) == []    # 沒揭曉成功就不存 AI 重點


async def test_auto_reveal_gives_up_and_dms_proposer_once(expired):
    r = expired
    r.thread.send.side_effect = discord.HTTPException(MagicMock(status=403, reason="Forbidden"), "no access")
    proposer = SimpleNamespace(send=AsyncMock())
    r.bot.get_user = lambda uid: proposer if uid == r.decision.proposer_id else None
    for _ in range(decide_cog.MAX_AUTO_REVEAL_ATTEMPTS + 2):
        await r.cog.check_deadlines.coro(r.cog)

    proposer.send.assert_awaited_once()                  # 放棄的那一次通知，之後不再重複
    assert f"/reveal {r.decision.id}" in proposer.send.call_args.args[0]


async def test_auto_reveal_dm_failure_does_not_break_loop(expired):
    r = expired
    r.thread.send.side_effect = discord.HTTPException(MagicMock(status=403, reason="Forbidden"), "no access")
    proposer = SimpleNamespace(send=AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403, reason="x"), "dm closed")))
    r.bot.get_user = lambda uid: proposer
    for _ in range(decide_cog.MAX_AUTO_REVEAL_ATTEMPTS + 2):
        await r.cog.check_deadlines.coro(r.cog)          # 私訊被拒也不能讓迴圈丟出例外

    proposer.send.assert_awaited_once()
    assert (await decisions.get_decision(r.decision.id)).status == "open"


async def test_auto_reveal_ai_failure_does_not_undo_reveal(expired):
    r = expired
    r.flow.side_effect = summarizer.SummarizerError("API down")
    await r.cog.check_deadlines.coro(r.cog)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert r.build.call_args.args[2] is None            # 揭曉結果顯示「AI 整理暫時無法使用」


async def test_auto_reveal_without_thread_posts_in_parent_channel(expired):
    r = expired
    await decisions.set_message(r.decision.id, None, 600)   # 開串失敗的備援情況
    r.decision = await decisions.get_decision(r.decision.id)
    await r.cog.check_deadlines.coro(r.cog)

    r.channel.send.assert_awaited_once()
    r.thread.send.assert_not_awaited()


# ---------- reveal_decision（不經過 interaction，給之後的自動揭曉用） ----------

async def test_reveal_decision_returns_stances_and_marks_revealed(revealable):
    r = revealable
    decision = await decisions.get_decision(r.decision.id)   # 重新讀取才有 thread_id
    result = await reveal_decision(r.bot, decision)

    assert result.points == ["時程可能太趕"]
    assert result.had_concerns
    assert decision.status == "revealed"
    assert (await decisions.get_decision(r.decision.id)).status == "revealed"
    r.thread.send.assert_awaited_once()
    assert await summaries.get_published_points(r.decision.id) == ["時程可能太趕"]


async def test_reveal_decision_raises_already_revealed_without_touching_status(revealable):
    r = revealable
    await decisions.set_status(r.decision.id, decisions.STATUS_REVEALED)   # 別人（/reveal 或自動揭曉）先揭曉了
    with pytest.raises(decide_cog.AlreadyRevealed):
        await reveal_decision(r.bot, r.decision)

    assert (await decisions.get_decision(r.decision.id)).status == "revealed"   # 不是我們改的，不能退回 open
    r.thread.send.assert_not_awaited()
    r.flow.assert_not_awaited()


async def test_reveal_loses_race_to_auto_reveal(revealable, monkeypatch):
    # reveal_error 檢查通過後，自動揭曉剛好先搶到
    r = revealable
    real_claim = decisions.claim_reveal

    async def auto_reveal_wins_first(decision_id):
        await decisions.set_status(decision_id, decisions.STATUS_REVEALED)
        return await real_claim(decision_id)               # → False
    monkeypatch.setattr(decisions, "claim_reveal", auto_reveal_wins_first)
    interaction = await run_reveal(r)

    interaction.followup.send.assert_awaited_once_with("這個決定已經揭曉過了。", ephemeral=True)
    assert (await decisions.get_decision(r.decision.id)).status == "revealed"   # 沒有被退回 open
    r.thread.send.assert_not_awaited()                                          # 沒有發第二張卡片
    r.flow.assert_not_awaited()


async def test_reveal_decision_restores_open_and_reraises_on_failure(revealable):
    r = revealable
    r.thread.send.side_effect = discord.HTTPException(MagicMock(status=500, reason="boom"), "boom")
    decision = await decisions.get_decision(r.decision.id)
    with pytest.raises(discord.HTTPException):
        await reveal_decision(r.bot, decision)

    assert decision.status == "open"
    assert (await decisions.get_decision(r.decision.id)).status == "open"


async def test_reveal_decision_without_any_channel_restores_open(revealable):
    r = revealable
    r.bot.get_channel = lambda cid: None
    r.bot.fetch_channel.side_effect = discord.NotFound(MagicMock(status=404, reason="Not Found"), "gone")
    with pytest.raises(LookupError):
        await reveal_decision(r.bot, r.decision)

    assert (await decisions.get_decision(r.decision.id)).status == "open"
    r.flow.assert_not_awaited()                          # 找不到頻道就不浪費 AI 呼叫


# ---------- on_interaction 依 custom_id 前綴分派 ----------

@pytest.mark.parametrize("custom_id, target", [("stance:5", "handle_stance_click"),
                                               ("record:5", "handle_record_click")])
async def test_on_interaction_dispatches_by_prefix(monkeypatch, custom_id, target):
    handlers = {name: AsyncMock() for name in ("handle_stance_click", "handle_record_click")}
    for name, mock in handlers.items():
        monkeypatch.setattr(decide_cog, name, mock)
    interaction = SimpleNamespace(type=discord.InteractionType.component, data={"custom_id": custom_id})
    await DecideCog(SimpleNamespace()).on_interaction(interaction)

    handlers[target].assert_awaited_once_with(interaction, 5)
    for name, mock in handlers.items():
        if name != target:
            mock.assert_not_awaited()


async def test_on_interaction_ignores_form_components(monkeypatch):
    handlers = {name: AsyncMock() for name in ("handle_stance_click", "handle_record_click")}
    for name, mock in handlers.items():
        monkeypatch.setattr(decide_cog, name, mock)
    interaction = SimpleNamespace(type=discord.InteractionType.component, data={"custom_id": "sform:5:submit"})
    await DecideCog(SimpleNamespace()).on_interaction(interaction)

    for mock in handlers.values():
        mock.assert_not_awaited()
