from datetime import date, datetime, timezone

from teamsync.models import Decision, Option, Stance, StanceType
from teamsync.records.decision_record import MESSAGE_LIMIT, as_code_block, fits_in_message, render_record

S, R, O = StanceType.SUPPORT, StanceType.RESERVED, StanceType.OPPOSE
DAY = date(2026, 11, 29)


def make_decision() -> Decision:
    return Decision(id=1, proposer_id=99, question="期末要做到什麼程度？",
                    deadline=datetime.now(timezone.utc), status="revealed",
                    options=[Option(11, "A", "過關就好"), Option(12, "B", "可以 demo")])


def make_stances() -> list[Stance]:
    return [
        Stance(1, 11, S), Stance(1, 12, R, "秘密理由一", anonymous=True),
        Stance(2, 11, O, "秘密理由二", anonymous=False), Stance(2, 12, S),
        Stance(3, 11, S), Stance(3, 12, S),
    ]


def test_record_has_decision_counts_and_resolution():
    text = render_record(make_decision(), make_stances(), [], "採用 B", "測試風險排進 issue", DAY)
    assert text.startswith("## 2026-11-29 期末要做到什麼程度？")
    assert "**What:** 採用 B" in text
    assert "- A. 過關就好（支持 2／保留 0／反對 1）" in text
    assert "- B. 可以 demo（支持 2／保留 1／反對 0）" in text
    assert "測試風險排進 issue" in text


def test_record_never_contains_names_or_raw_reasons():
    text = render_record(make_decision(), make_stances(), ["時間不夠"], "採用 B", "x", DAY)
    assert "秘密理由一" not in text and "秘密理由二" not in text
    assert "<@" not in text


def test_record_includes_published_ai_points_only_when_given():
    without = render_record(make_decision(), make_stances(), [], "採用 B", "x", DAY)
    assert "AI 整理" not in without
    with_points = render_record(make_decision(), make_stances(), ["時間不夠", "沒人會修"], "採用 B", "x", DAY)
    assert "AI 整理，經提議者確認" in with_points
    assert "- 時間不夠" in with_points and "- 沒人會修" in with_points


def test_record_blank_resolution_is_marked():
    text = render_record(make_decision(), make_stances(), [], "採用 B", "   ", DAY)
    assert "（未填寫）" in text


def test_record_with_no_stances_shows_zero_counts():
    text = render_record(make_decision(), [], [], "採用 A", "", DAY)
    assert "（支持 0／保留 0／反對 0）" in text


def test_code_block_default_fence_is_three_backticks():
    assert as_code_block("hello") == "```markdown\nhello\n```"


def test_code_block_fence_grows_so_user_backticks_cannot_break_out():
    block = as_code_block("前面 ``` 後面 ````` 更後面")
    assert block.startswith("``````markdown\n") and block.endswith("\n``````")


def test_fits_in_message_boundary():
    assert fits_in_message("a" * MESSAGE_LIMIT)
    assert not fits_in_message("a" * (MESSAGE_LIMIT + 1))
