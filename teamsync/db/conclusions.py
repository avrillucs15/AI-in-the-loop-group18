from __future__ import annotations

from teamsync.db.connection import connect, now_iso


async def save_conclusion(decision_id: int, final_decision: str, resolution_note: str) -> None:
    """存提議者的最終決定與保留意見處理方式；同一個決定重寫就覆蓋。"""
    final_decision = final_decision.strip()
    if not final_decision:
        raise ValueError("最終決定不能空白。")
    async with connect() as db:
        await db.execute(
            "INSERT OR REPLACE INTO conclusions (decision_id, final_decision, resolution_note, concluded_at)"
            " VALUES (?, ?, ?, ?)",
            (decision_id, final_decision, resolution_note.strip(), now_iso()),
        )
        await db.commit()


async def get_conclusion(decision_id: int) -> tuple[str, str] | None:
    """回傳 (最終決定, 處理方式)；還沒有結論回傳 None。"""
    async with connect() as db:
        cur = await db.execute(
            "SELECT final_decision, resolution_note FROM conclusions WHERE decision_id = ?",
            (decision_id,),
        )
        row = await cur.fetchone()
    return None if row is None else (row[0], row[1] or "")
