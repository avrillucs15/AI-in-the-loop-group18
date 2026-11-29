from datetime import datetime, timezone

import pytest

from teamsync.cogs.conclude import conclude_error
from teamsync.db import conclusions, decisions, summaries
from teamsync.db.connection import init_db


async def make_decision(tmp_path, proposer_id=3):
    await init_db(str(tmp_path / "test.db"))
    return await decisions.create_decision(1, 2, proposer_id, "Q", ["x", "y"], datetime.now(timezone.utc))


# ---------- db/conclusions.py ----------

async def test_save_and_get_conclusion(tmp_path):
    d = await make_decision(tmp_path)
    await conclusions.save_conclusion(d.id, "  採用 B  ", " 測試風險排進 issue ")
    assert await conclusions.get_conclusion(d.id) == ("採用 B", "測試風險排進 issue")


async def test_get_conclusion_missing_returns_none(tmp_path):
    d = await make_decision(tmp_path)
    assert await conclusions.get_conclusion(d.id) is None


async def test_save_conclusion_twice_overwrites(tmp_path):
    d = await make_decision(tmp_path)
    await conclusions.save_conclusion(d.id, "採用 A", "")
    await conclusions.save_conclusion(d.id, "改採用 B", "補充")
    assert await conclusions.get_conclusion(d.id) == ("改採用 B", "補充")


async def test_save_conclusion_rejects_blank_final_decision(tmp_path):
    d = await make_decision(tmp_path)
    with pytest.raises(ValueError):
        await conclusions.save_conclusion(d.id, "   ", "x")


async def test_empty_resolution_is_allowed(tmp_path):
    d = await make_decision(tmp_path)
    await conclusions.save_conclusion(d.id, "採用 A", "")
    assert await conclusions.get_conclusion(d.id) == ("採用 A", "")


# ---------- db/summaries.get_published_points ----------

async def test_published_points_only_returns_published(tmp_path):
    d = await make_decision(tmp_path)
    await summaries.save_summary(d.id, ["沒發布的"], "discarded")
    await summaries.save_summary(d.id, [], "failed")
    assert await summaries.get_published_points(d.id) == []
    await summaries.save_summary(d.id, ["顧慮一", "顧慮二"], "published")
    assert await summaries.get_published_points(d.id) == ["顧慮一", "顧慮二"]


# ---------- conclude_error ----------

async def test_conclude_error_rules(tmp_path):
    d = await make_decision(tmp_path, proposer_id=3)
    assert "找不到" in conclude_error(None, 3)
    assert "只有提議者" in conclude_error(d, 999)
    assert "還沒揭曉" in conclude_error(d, 3)                    # status = open
    d.status = decisions.STATUS_REVEALED
    assert conclude_error(d, 3) is None                          # 揭曉後的提議者可以
    assert "只有提議者" in conclude_error(d, 999)
    d.status = decisions.STATUS_CONCLUDED
    assert "已經下過結論" in conclude_error(d, 3)
