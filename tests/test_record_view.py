from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from teamsync.db import decisions, stances
from teamsync.db.connection import connect, init_db
from teamsync.models import Stance, StanceType
from teamsync.ui import record_view
from teamsync.ui.record_view import (
    DM_FAILED_MESSAGE, NOT_FOUND_MESSAGE, NOT_REVEALED_MESSAGE, display_names, handle_record_click,
    make_record_view, named_user_ids,
)

DEADLINE = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
ANON, NAMED = 10, 11


def test_named_user_ids_excludes_anonymous_stances():
    rows = [Stance(ANON, 1, StanceType.SUPPORT, anonymous=True),
            Stance(NAMED, 1, StanceType.OPPOSE, "太趕", anonymous=False),
            Stance(NAMED, 2, StanceType.SUPPORT, anonymous=False)]
    assert named_user_ids(rows) == [NAMED]


async def test_record_view_is_persistent_button():
    view = make_record_view(7)
    assert view.timeout is None
    [button] = view.children
    assert (button.label, button.custom_id) == ("看表決紀錄", "record:7")


async def test_display_names_falls_back_to_mention_when_member_left():
    guild = SimpleNamespace(
        get_member=lambda uid: SimpleNamespace(display_name="小明") if uid == 1 else None,
        fetch_member=AsyncMock(side_effect=discord.NotFound(MagicMock(status=404, reason="x"), "x")))
    assert await display_names(guild, [1, 2]) == {1: "小明", 2: "<@2>"}


# ---------- 按下「看表決紀錄」 ----------

def fake_interaction():
    guild = SimpleNamespace(get_member=lambda uid: None,
                            fetch_member=AsyncMock(side_effect=lambda uid: SimpleNamespace(display_name=f"user{uid}")))
    return SimpleNamespace(user=SimpleNamespace(id=99, send=AsyncMock()), guild=guild,
                           response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock()),
                           followup=SimpleNamespace(send=AsyncMock()))


@pytest.fixture
async def revealed(tmp_path, monkeypatch):
    """已揭曉、兩人表態（10 匿名、11 具名）的決定，並把 B 的 build_record_embeds 換成可觀察的假函式。"""
    await init_db(str(tmp_path / "test.db"))
    decision = await decisions.create_decision(1, 2, 3, "期末要做到什麼程度？", ["過關就好", "可以 demo"], DEADLINE)
    opt_a = decision.options[0].id
    await stances.save_stances(decision.id, ANON, [Stance(ANON, opt_a, StanceType.RESERVED, "怕來不及")])
    await stances.save_stances(decision.id, NAMED, [Stance(NAMED, opt_a, StanceType.OPPOSE, "太趕", anonymous=False)])
    await decisions.set_status(decision.id, decisions.STATUS_REVEALED)
    embeds = [discord.Embed(title="表決紀錄 1/2"), discord.Embed(title="表決紀錄 2/2")]
    build = MagicMock(return_value=embeds)
    monkeypatch.setattr(record_view.reveal_ui, "build_record_embeds", build, raising=False)
    return SimpleNamespace(decision=decision, embeds=embeds, build=build)


async def test_click_sends_every_record_embed_by_dm(revealed):
    r = revealed
    interaction = fake_interaction()
    await handle_record_click(interaction, r.decision.id)

    sent = [c.kwargs["embed"] for c in interaction.user.send.call_args_list]
    assert sent == r.embeds                              # 每個 embed 各發一則，避免一則超過 6000 字
    assert "已把決定" in interaction.followup.send.call_args.args[0]


async def test_click_looks_up_only_named_users(revealed):
    r = revealed
    interaction = fake_interaction()
    await handle_record_click(interaction, r.decision.id)

    shown_decision, rows, names = r.build.call_args.args
    assert shown_decision.id == r.decision.id and len(rows) == 2
    assert names == {NAMED: f"user{NAMED}"}              # 匿名的 10 不會被查名字，也不會傳給顯示函式
    interaction.guild.fetch_member.assert_awaited_once_with(NAMED)


async def test_click_after_conclude_still_works(revealed):
    r = revealed
    await decisions.set_status(r.decision.id, decisions.STATUS_CONCLUDED)
    interaction = fake_interaction()
    await handle_record_click(interaction, r.decision.id)

    assert interaction.user.send.await_count == len(r.embeds)


async def test_click_before_reveal_is_rejected(revealed):
    r = revealed
    await decisions.set_status(r.decision.id, decisions.STATUS_OPEN)
    interaction = fake_interaction()
    await handle_record_click(interaction, r.decision.id)

    interaction.response.send_message.assert_awaited_once_with(NOT_REVEALED_MESSAGE, ephemeral=True)
    interaction.user.send.assert_not_awaited()
    r.build.assert_not_called()


async def test_click_after_deadline_but_before_reveal_is_rejected(revealed):
    # 期限已過但還停在 open（自動揭曉沒跑到或失敗）時，不能看原文；不能靠 is_open() 判斷
    r = revealed
    await decisions.set_status(r.decision.id, decisions.STATUS_OPEN)
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    async with connect() as db:
        await db.execute("UPDATE decisions SET deadline = ? WHERE id = ?", (past.isoformat(), r.decision.id))
        await db.commit()
    interaction = fake_interaction()
    await handle_record_click(interaction, r.decision.id)

    interaction.response.send_message.assert_awaited_once_with(NOT_REVEALED_MESSAGE, ephemeral=True)
    interaction.user.send.assert_not_awaited()
    r.build.assert_not_called()


async def test_click_with_unknown_status_is_rejected(revealed, monkeypatch):
    r = revealed
    real_get = record_view.get_decision

    async def weird_status(decision_id):
        d = await real_get(decision_id)
        d.status = "archived"
        return d
    monkeypatch.setattr(record_view, "get_decision", weird_status)
    interaction = fake_interaction()
    await handle_record_click(interaction, r.decision.id)

    interaction.response.send_message.assert_awaited_once_with(NOT_REVEALED_MESSAGE, ephemeral=True)
    interaction.user.send.assert_not_awaited()


async def test_click_unknown_decision(revealed):
    interaction = fake_interaction()
    await handle_record_click(interaction, 9999)

    interaction.response.send_message.assert_awaited_once_with(NOT_FOUND_MESSAGE, ephemeral=True)
    interaction.user.send.assert_not_awaited()


async def test_closed_dms_get_ephemeral_hint(revealed):
    r = revealed
    interaction = fake_interaction()
    interaction.user.send.side_effect = discord.Forbidden(MagicMock(status=403, reason="Forbidden"), "closed")
    await handle_record_click(interaction, r.decision.id)

    interaction.followup.send.assert_awaited_once_with(DM_FAILED_MESSAGE, ephemeral=True)
