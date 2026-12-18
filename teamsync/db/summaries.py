import json

from teamsync.db.connection import connect, now_iso

VALID_STATUSES = {"published", "discarded", "failed"}


async def save_summary(decision_id: int, points: list[str], status: str) -> None:
    if status not in VALID_STATUSES:
        raise ValueError(f"status must be one of: {', '.join(sorted(VALID_STATUSES))}")
    if any(not isinstance(point, str) for point in points):
        raise ValueError("points must contain only strings")

    async with connect() as db:
        await db.execute(
            "INSERT INTO ai_summaries (decision_id, points_json, status, created_at)"
            " VALUES (?, ?, ?, ?)",
            (decision_id, json.dumps(points, ensure_ascii=False), status, now_iso()),
        )
        await db.commit()


async def get_published_points(decision_id: int) -> list[str]:
    """最近一次放進揭曉結果（published）的 AI 摘要重點；沒發布過（AI 失敗、沒有保留／反對意見）回傳空陣列。
    /conclude 產生決策紀錄時使用，只取已公開過的，不會把成員沒看過的內容寫進紀錄。"""
    async with connect() as db:
        cur = await db.execute(
            "SELECT points_json FROM ai_summaries WHERE decision_id = ? AND status = 'published'"
            " ORDER BY id DESC LIMIT 1",
            (decision_id,),
        )
        row = await cur.fetchone()
    return json.loads(row[0]) if row else []
