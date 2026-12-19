from datetime import datetime, timezone

import pytest

from teamsync.db import decisions, stances
from teamsync.db.connection import init_db
from teamsync.models import Decision, Option, Stance, StanceType
from teamsync.ui.stance_form import (
    REASON_MAX_LENGTH,
    StanceFormError,
    FORM_PREFIX,
    STANCE_BUTTON_PREFIX,
    ReasonModal,
    StanceFormView,
    build_stances,
    format_summary,
    options_needing_reason,
)

S, R, O = StanceType.SUPPORT, StanceType.RESERVED, StanceType.OPPOSE


def make_decision() -> Decision:
    return Decision(id=1, proposer_id=99, question="期末要做到什麼程度？",
                    deadline=datetime.now(timezone.utc), status="open",
                    options=[Option(11, "A", "過關就好"), Option(12, "B", "可以 demo")])


# ---------- build_stances ----------

def test_build_stances_all_support_needs_no_reason():
    d = make_decision()
    result = build_stances(7, d, {11: S, 12: S}, {}, anonymous=True)
    assert [(s.option_id, s.stance, s.reason, s.anonymous) for s in result] == [
        (11, S, None, True), (12, S, None, True)]


def test_build_stances_keeps_reason_for_reserved_and_oppose():
    d = make_decision()
    result = build_stances(7, d, {11: R, 12: O}, {11: "  時間不夠 ", 12: "想放作品集"}, anonymous=False)
    assert [(s.stance, s.reason, s.anonymous) for s in result] == [
        (R, "時間不夠", False), (O, "想放作品集", False)]


def test_build_stances_drops_reason_when_support():
    d = make_decision()
    result = build_stances(7, d, {11: S, 12: S}, {11: "舊理由"}, anonymous=True)
    assert result[0].reason is None


def test_build_stances_requires_every_option():
    with pytest.raises(StanceFormError, match="B"):
        build_stances(7, make_decision(), {11: S}, {}, anonymous=True)


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_build_stances_requires_reason_for_oppose(reason):
    reasons = {} if reason is None else {12: reason}
    with pytest.raises(StanceFormError, match="選項 B"):
        build_stances(7, make_decision(), {11: S, 12: O}, reasons, anonymous=True)


def test_build_stances_rejects_too_long_reason():
    with pytest.raises(StanceFormError):
        build_stances(7, make_decision(), {11: R, 12: S}, {11: "字" * (REASON_MAX_LENGTH + 1)}, anonymous=True)


def test_options_needing_reason():
    d = make_decision()
    assert [o.label for o in options_needing_reason(d, {11: S, 12: R})] == ["B"]
    assert options_needing_reason(d, {11: S, 12: S}) == []


def test_format_summary_shows_mode_and_reason():
    d = make_decision()
    text = format_summary(d, build_stances(7, d, {11: S, 12: O}, {12: "想放作品集"}, anonymous=True))
    assert "匿名" in text and "A. 過關就好：支持" in text and "B. 可以 demo：反對（理由：想放作品集）" in text


# ---------- db/stances.py ----------

async def test_restance_with_multiple_options_overwrites(tmp_path):
    await init_db(str(tmp_path / "test.db"))
    d = await decisions.create_decision(1, 2, 3, "Q", ["x", "y"], datetime.now(timezone.utc))
    a, b = (o.id for o in d.options)

    await stances.save_stances(d.id, 10, [Stance(10, a, R, "再想想"), Stance(10, b, O, "不要")])
    await stances.save_stances(d.id, 10, [Stance(10, a, S), Stance(10, b, S, anonymous=False)])

    rows = await stances.get_stances(d.id)
    assert {(s.option_id, s.stance, s.reason) for s in rows} == {(a, S, None), (b, S, None)}


async def test_get_responder_ids_unique_in_order(tmp_path):
    await init_db(str(tmp_path / "test.db"))
    d = await decisions.create_decision(1, 2, 3, "Q", ["x", "y"], datetime.now(timezone.utc))
    a, b = (o.id for o in d.options)

    assert await stances.get_responder_ids(d.id) == []
    await stances.save_stances(d.id, 20, [Stance(20, a, S), Stance(20, b, S)])
    await stances.save_stances(d.id, 10, [Stance(10, a, O, "不要"), Stance(10, b, S)])
    assert await stances.get_responder_ids(d.id) == [20, 10]

    # 20 重新表態後排到最後
    await stances.save_stances(d.id, 20, [Stance(20, a, R, "再想想"), Stance(20, b, S)])
    assert await stances.get_responder_ids(d.id) == [10, 20]


# ---------- 表單版面（Discord 限制：最多 5 列、label 長度） ----------

async def test_form_fits_discord_limits_and_prefills_previous():
    d = make_decision()
    d.options.append(Option(13, "C", "非常長的選項文字" * 30))
    view = StanceFormView(d, 7, [Stance(7, 12, O, "舊理由", anonymous=False)])

    rows = view.to_components()
    assert len(rows) == 5                       # 3 個立場選單 + 具名選單 + 送出鈕
    ids = [c["custom_id"] for r in rows for c in r["components"]]
    assert len(set(ids)) == len(ids)
    assert all(i.startswith(FORM_PREFIX) and not i.startswith(STANCE_BUTTON_PREFIX) for i in ids)
    assert view.choices == {12: O} and view.reasons == {12: "舊理由"} and view.anonymous is False

    view.choices.update({11: R, 13: O})
    modal = ReasonModal(view, options_needing_reason(d, view.choices))
    fields = [r["components"][0] for r in modal.to_dict()["components"]]
    assert len(fields) == 3
    assert all(len(f["label"]) <= 45 and f["required"] for f in fields)
    assert fields[1]["value"] == "舊理由"       # 重新表態時帶入上次的理由


# ---------- 多人同時表態：表單 custom_id 不能互相覆蓋 ----------

def _custom_ids(view) -> set[str]:
    return {c["custom_id"] for r in view.to_components() for c in r["components"]}


async def test_forms_for_same_decision_have_distinct_custom_ids():
    d = make_decision()
    a, b = StanceFormView(d, 7, []), StanceFormView(d, 8, [])
    again = StanceFormView(d, 7, [])            # 同一人重開表單也要不同
    assert _custom_ids(a).isdisjoint(_custom_ids(b))
    assert _custom_ids(a).isdisjoint(_custom_ids(again))


async def test_view_store_routes_each_user_to_own_form():
    """重現 bug：ephemeral 表單在 discord.py 裡都登記在 message_id=None 底下。"""
    from discord.ui.view import ViewStore

    d = make_decision()
    store = ViewStore(state=None)
    a, b = StanceFormView(d, 7, []), StanceFormView(d, 8, [])
    store.add_view(a, None)                     # A 先按「表態」
    store.add_view(b, None)                     # B 接著按「表態」

    a_select = next(i for i in a.children if getattr(i, "option_id", None) == 11)
    key = (a_select.type.value, a_select.custom_id)
    assert store._views[None][key].view is a    # A 的選單仍然送到 A 的表單

    b.stop()
    store.remove_view(b)                        # B 送出後
    assert store._views[None][key].view is a    # A 的表單不受影響
    a.stop()                                    # 收掉 view 的逾時計時器
