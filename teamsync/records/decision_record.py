from __future__ import annotations

from datetime import date

from teamsync.models import Decision, Stance
from teamsync.ui.reveal import STANCE_LABELS, STANCE_ORDER, tally

# Discord 單則訊息上限 2000 字；整則訊息（含程式碼區塊）超過就改用檔案附上
MESSAGE_LIMIT = 2000


def render_record(decision: Decision, stances: list[Stance], summary_points: list[str],
                  final_decision: str, resolution_note: str,
                  concluded_on: date | None = None) -> str:
    """產生可直接貼進 DECISIONS.md 的 Markdown。

    只放各立場人數與提議者已確認發布的 AI 重點；不放任何人的名字或原始理由，
    因為表態預設匿名，紀錄會進 repo、會被更多人看到。
    """
    day = (concluded_on or date.today()).isoformat()
    counts = tally(decision, stances)

    lines = [f"## {day} {decision.question}",
             f"**What:** {final_decision.strip()}"]

    option_lines = []
    for option in decision.options:
        per_stance = "／".join(f"{STANCE_LABELS[t]} {counts[option.id][t]}" for t in STANCE_ORDER)
        option_lines.append(f"- {option.label}. {option.text}（{per_stance}）")
    lines.append("**Options:**")
    lines += option_lines

    if summary_points:
        lines.append("**保留／反對意見（AI 整理，經提議者確認）：**")
        lines += [f"- {point}" for point in summary_points]

    note = resolution_note.strip()
    lines.append(f"**Why / 保留意見的處理：** {note if note else '（未填寫）'}")
    return "\n".join(lines)


def as_code_block(text: str) -> str:
    """包成 Markdown 程式碼區塊。圍欄比內文最長的連續反引號再長一個，使用者輸入的 ``` 不會把區塊截斷。"""
    longest = run = 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return f"{fence}markdown\n{text}\n{fence}"


def fits_in_message(message: str) -> bool:
    return len(message) <= MESSAGE_LIMIT
