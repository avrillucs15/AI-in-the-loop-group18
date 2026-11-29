from datetime import datetime, timezone
from types import SimpleNamespace

import discord
import pytest

from teamsync.ai import summarizer
from teamsync.ai.confirm_view import ConfirmSummaryView
from teamsync.models import Decision, Option, Stance, StanceType


class FakeMessage:
    async def edit(self, **kwargs):
        self.edited_view = kwargs.get("view")


class FakeResponse:
    def __init__(self):
        self.sent = []
        self.edited = None

    async def send_message(self, *args, **kwargs):
        self.sent.append((args, kwargs))

    async def edit_message(self, **kwargs):
        self.edited = kwargs


class FakeInteraction:
    def __init__(self, user_id):
        self.user = SimpleNamespace(id=user_id)
        self.response = FakeResponse()


class FakeUser:
    def __init__(self, user_id, choice=None):
        self.id = user_id
        self.choice = choice
        self.messages = []

    async def send(self, content, **kwargs):
        self.messages.append((content, kwargs))
        view = kwargs.get("view")
        if view is not None and self.choice is not None:
            button = view.children[0 if self.choice else 1]
            await button.callback(FakeInteraction(self.id))
        return FakeMessage()


class FakeDestination(discord.abc.Messageable):
    def __init__(self):
        self.messages = []

    async def send(self, content, **kwargs):
        self.messages.append((content, kwargs))


class FakeBot:
    def __init__(self, user, destination):
        self.user = user
        self.destination = destination
        self.requested_channel_id = None

    def get_user(self, user_id):
        return self.user if self.user.id == user_id else None

    async def fetch_user(self, user_id):
        return self.user

    def get_channel(self, channel_id):
        self.requested_channel_id = channel_id
        return self.destination

    async def fetch_channel(self, channel_id):
        self.requested_channel_id = channel_id
        return self.destination


def make_decision(thread_id=200):
    return Decision(
        id=1,
        proposer_id=10,
        question="要採用哪個方案？",
        deadline=datetime.now(timezone.utc),
        status="open",
        options=[Option(id=11, label="A", text="方案 A")],
        thread_id=thread_id,
        channel_id=100,
    )


@pytest.mark.asyncio
async def test_run_summary_flow_filters_stances_and_publishes_to_thread(monkeypatch):
    user = FakeUser(10, choice=True)
    destination = FakeDestination()
    bot = FakeBot(user, destination)
    decision = make_decision()
    captured = {}
    saved = []

    async def fake_summarize(question, options, concerns):
        captured["question"] = question
        captured["options"] = options
        captured["concerns"] = concerns
        return ["時程可能不足"]

    async def fake_save_summary(decision_id, points, status):
        saved.append((decision_id, points, status))

    monkeypatch.setattr(summarizer, "summarize", fake_summarize)
    monkeypatch.setattr(summarizer, "save_summary", fake_save_summary)

    await summarizer.run_summary_flow(
        bot,
        decision,
        [
            Stance(1, 11, StanceType.SUPPORT, "不送入摘要"),
            Stance(2, 11, StanceType.RESERVED),
            Stance(3, 11, StanceType.RESERVED, "  時程很緊  "),
            Stance(4, 11, StanceType.OPPOSE, "需要更多人力"),
            Stance(5, 999, StanceType.OPPOSE, "不存在的選項"),
        ],
    )

    assert captured["question"] == decision.question
    assert [(c.option_label, c.stance, c.reason) for c in captured["concerns"]] == [
        ("A", StanceType.RESERVED, "時程很緊"),
        ("A", StanceType.OPPOSE, "需要更多人力"),
    ]
    assert bot.requested_channel_id == decision.thread_id
    assert destination.messages[0][0].endswith("• 時程可能不足")
    assert saved == [(decision.id, ["時程可能不足"], "published")]
    mentions = user.messages[0][1]["allowed_mentions"]
    assert not mentions.everyone
    assert not mentions.users
    assert not mentions.roles
    assert not mentions.replied_user


@pytest.mark.asyncio
async def test_run_summary_flow_records_proposer_discard(monkeypatch):
    user = FakeUser(10, choice=False)
    destination = FakeDestination()
    bot = FakeBot(user, destination)
    saved = []

    async def fake_summarize(*args):
        return ["顧慮"]

    async def fake_save_summary(decision_id, points, status):
        saved.append((decision_id, points, status))

    monkeypatch.setattr(summarizer, "summarize", fake_summarize)
    monkeypatch.setattr(summarizer, "save_summary", fake_save_summary)

    await summarizer.run_summary_flow(
        bot, make_decision(), [Stance(1, 11, StanceType.OPPOSE, "顧慮")]
    )

    assert saved == [(1, ["顧慮"], "discarded")]
    assert destination.messages == []


@pytest.mark.asyncio
async def test_run_summary_flow_marks_generation_failure_and_notifies_proposer(monkeypatch):
    user = FakeUser(10)
    bot = FakeBot(user, FakeDestination())
    saved = []

    async def fail_summary(*args):
        raise summarizer.SummarizerError("model unavailable")

    async def fake_save_summary(decision_id, points, status):
        saved.append((decision_id, points, status))

    monkeypatch.setattr(summarizer, "summarize", fail_summary)
    monkeypatch.setattr(summarizer, "save_summary", fake_save_summary)

    await summarizer.run_summary_flow(
        bot, make_decision(), [Stance(1, 11, StanceType.OPPOSE, "顧慮")]
    )

    assert saved == [(1, [], "failed")]
    assert "摘要產生失敗" in user.messages[0][0]


@pytest.mark.asyncio
async def test_run_summary_flow_marks_empty_model_output_as_failure(monkeypatch):
    user = FakeUser(10)
    bot = FakeBot(user, FakeDestination())
    saved = []

    async def empty_summary(*args):
        return []

    async def fake_save_summary(decision_id, points, status):
        saved.append((decision_id, points, status))

    monkeypatch.setattr(summarizer, "summarize", empty_summary)
    monkeypatch.setattr(summarizer, "save_summary", fake_save_summary)

    await summarizer.run_summary_flow(
        bot, make_decision(), [Stance(1, 11, StanceType.OPPOSE, "顧慮")]
    )

    assert saved == [(1, [], "failed")]
    assert "摘要產生失敗" in user.messages[0][0]


@pytest.mark.asyncio
async def test_run_summary_flow_skips_without_written_concerns(monkeypatch):
    user = FakeUser(10)
    bot = FakeBot(user, FakeDestination())

    async def unexpected_summary(*args):
        pytest.fail("summarize must not be called without written concerns")

    async def unexpected_save(*args):
        pytest.fail("no summary row should be saved without concerns")

    monkeypatch.setattr(summarizer, "summarize", unexpected_summary)
    monkeypatch.setattr(summarizer, "save_summary", unexpected_save)

    await summarizer.run_summary_flow(
        bot, make_decision(), [Stance(1, 11, StanceType.OPPOSE, "  ")]
    )

    assert user.messages == []


@pytest.mark.asyncio
async def test_confirmation_view_rejects_non_proposer():
    view = ConfirmSummaryView(proposer_id=10)
    interaction = FakeInteraction(user_id=99)

    await view.children[0].callback(interaction)

    assert view.approved is None
    assert "只有提議者" in interaction.response.sent[0][0][0]


@pytest.mark.asyncio
async def test_run_summary_flow_falls_back_to_original_channel(monkeypatch):
    user = FakeUser(10, choice=True)
    destination = FakeDestination()
    bot = FakeBot(user, destination)

    async def fake_summarize(*args):
        return ["顧慮"]

    async def fake_save_summary(*args):
        return None

    monkeypatch.setattr(summarizer, "summarize", fake_summarize)
    monkeypatch.setattr(summarizer, "save_summary", fake_save_summary)

    await summarizer.run_summary_flow(
        bot,
        make_decision(thread_id=None),
        [Stance(1, 11, StanceType.OPPOSE, "顧慮")],
    )

    assert bot.requested_channel_id == 100


@pytest.mark.asyncio
async def test_run_summary_flow_records_timeout_as_discarded(monkeypatch):
    user = FakeUser(10)
    bot = FakeBot(user, FakeDestination())
    saved = []

    class TimedOutView:
        def __init__(self, proposer_id):
            self.approved = None
            self.message = None

        async def wait(self):
            return True

    async def fake_summarize(*args):
        return ["顧慮"]

    async def fake_save_summary(decision_id, points, status):
        saved.append((decision_id, points, status))

    monkeypatch.setattr(summarizer, "ConfirmSummaryView", TimedOutView)
    monkeypatch.setattr(summarizer, "summarize", fake_summarize)
    monkeypatch.setattr(summarizer, "save_summary", fake_save_summary)

    await summarizer.run_summary_flow(
        bot, make_decision(), [Stance(1, 11, StanceType.OPPOSE, "顧慮")]
    )

    assert saved == [(1, ["顧慮"], "discarded")]
    assert bot.destination.messages == []
