from datetime import datetime, timezone

from teamsync.ai import summarizer
from teamsync.models import Decision, Option, Stance, StanceType


def make_decision():
    return Decision(
        id=1,
        proposer_id=10,
        question="要採用哪個方案？",
        deadline=datetime.now(timezone.utc),
        status="revealed",
        options=[Option(id=11, label="A", text="方案 A")],
        thread_id=200,
        channel_id=100,
    )


async def test_summarize_stances_sends_only_written_concerns(monkeypatch):
    decision = make_decision()
    captured = {}

    async def fake_summarize(question, options, concerns):
        captured.update(question=question, options=options, concerns=concerns)
        return ["時程可能不足"]

    monkeypatch.setattr(summarizer, "summarize", fake_summarize)

    points = await summarizer.summarize_stances(
        decision,
        [
            Stance(1, 11, StanceType.SUPPORT, "不送入摘要"),
            Stance(2, 11, StanceType.RESERVED),
            Stance(3, 11, StanceType.RESERVED, "  時程很緊  "),
            Stance(4, 11, StanceType.OPPOSE, "需要更多人力"),
            Stance(5, 999, StanceType.OPPOSE, "不存在的選項"),
        ],
    )

    assert points == ["時程可能不足"]
    assert captured["question"] == decision.question
    assert [(c.option_label, c.stance, c.reason) for c in captured["concerns"]] == [
        ("A", StanceType.RESERVED, "時程很緊"),
        ("A", StanceType.OPPOSE, "需要更多人力"),
    ]


async def test_summarize_stances_without_written_concerns_skips_api(monkeypatch):
    async def unexpected_summarize(*args):
        raise AssertionError("沒有保留／反對理由時不應呼叫 AI")

    monkeypatch.setattr(summarizer, "summarize", unexpected_summarize)

    points = await summarizer.summarize_stances(
        make_decision(),
        [Stance(1, 11, StanceType.SUPPORT, "不送入摘要"), Stance(2, 11, StanceType.OPPOSE, "  ")],
    )

    assert points == []


async def test_summarize_stances_returns_none_on_generation_failure(monkeypatch):
    async def failing_summarize(*args):
        raise summarizer.SummarizerError("API down")

    monkeypatch.setattr(summarizer, "summarize", failing_summarize)

    points = await summarizer.summarize_stances(
        make_decision(), [Stance(1, 11, StanceType.OPPOSE, "需要更多人力")]
    )

    assert points is None


async def test_summarize_stances_keeps_empty_model_output_as_no_concerns(monkeypatch):
    # system prompt 規定沒有實質顧慮時輸出空陣列，這是正常結果，不是失敗（#17）
    async def empty_summarize(*args):
        return []

    monkeypatch.setattr(summarizer, "summarize", empty_summarize)

    points = await summarizer.summarize_stances(
        make_decision(), [Stance(1, 11, StanceType.OPPOSE, "我還在想")]
    )

    assert points == []
