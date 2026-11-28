from datetime import datetime, timezone

import pytest

from teamsync.db import decisions
from teamsync.db.connection import init_db


@pytest.mark.asyncio
async def test_decision_retains_original_channel_id(tmp_path):
    await init_db(str(tmp_path / "decisions.db"))
    created = await decisions.create_decision(
        1,
        22,
        3,
        "問題",
        ["選項 A", "選項 B"],
        datetime.now(timezone.utc),
    )

    loaded = await decisions.get_decision(created.id)

    assert created.channel_id == 22
    assert loaded is not None
    assert loaded.channel_id == 22
