import json
import logging
import os
from pathlib import Path

import discord
from anthropic import APIError, AsyncAnthropic
from dotenv import load_dotenv

from teamsync.ai.confirm_view import ConfirmSummaryView
from teamsync.db.summaries import save_summary
from teamsync.models import Concern, Decision, Option, Stance, StanceType

SYSTEM_PROMPT_PATH = Path(__file__).with_name("system_prompt.md")
ENV_FILE_PATH = Path(__file__).resolve().parents[2] / ".env"
logger = logging.getLogger(__name__)


class SummarizerError(Exception):
    pass


async def summarize(question: str, options: list[Option], concerns: list[Concern]) -> list[str]:
    if not concerns:
        return []

    load_dotenv(ENV_FILE_PATH)
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    model = os.getenv("ANTHROPIC_MODEL", "").strip()
    if not api_key:
        raise SummarizerError("ANTHROPIC_API_KEY is not configured.")
    if not model:
        raise SummarizerError("ANTHROPIC_MODEL is not configured.")

    prompt_data = {
        "question": question,
        "options": [{"label": option.label, "text": option.text} for option in options],
        "concerns": [
            {
                "option_label": concern.option_label,
                "stance": concern.stance.value,
                "reason": concern.reason,
            }
            for concern in concerns
        ],
    }

    client = AsyncAnthropic(api_key=api_key)
    try:
        response = await client.messages.create(
            model=model,
            max_tokens=1024,
            system=SYSTEM_PROMPT_PATH.read_text(encoding="utf-8"),
            messages=[
                {
                    "role": "user",
                    "content": json.dumps(prompt_data, ensure_ascii=False),
                }
            ],
        )
    except APIError as exc:
        raise SummarizerError("Anthropic API request failed.") from exc
    finally:
        await client.close()

    response_text = "".join(
        block.text for block in response.content if block.type == "text"
    )
    try:
        points = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise SummarizerError("The model response is not valid JSON.") from exc

    if (
        not isinstance(points, list)
        or len(points) > 3
        or any(not isinstance(point, str) or not point.strip() for point in points)
    ):
        raise SummarizerError(
            "The model response must be an array of up to 3 non-empty strings."
        )

    return [point.strip() for point in points]


async def run_summary_flow(
    bot: discord.Client, decision: Decision, stances: list[Stance]
) -> None:
    labels = {option.id: option.label for option in decision.options}
    concerns = [
        Concern(
            option_label=labels[stance.option_id],
            stance=stance.stance,
            reason=stance.reason.strip(),
        )
        for stance in stances
        if stance.stance in {StanceType.RESERVED, StanceType.OPPOSE}
        and stance.reason is not None
        and stance.reason.strip()
        and stance.option_id in labels
    ]
    if not concerns:
        return

    try:
        points = await summarize(decision.question, decision.options, concerns)
    except SummarizerError:
        await save_summary(decision.id, [], "failed")
        logger.exception("Could not generate summary for decision %s.", decision.id)
        await _notify_proposer(
            bot, decision.proposer_id, "摘要產生失敗，原始揭曉內容不受影響。"
        )
        return

    if not points:
        await save_summary(decision.id, [], "failed")
        logger.error("Summary generation returned no points for decision %s.", decision.id)
        await _notify_proposer(
            bot, decision.proposer_id, "摘要產生失敗，原始揭曉內容不受影響。"
        )
        return

    try:
        proposer = await _fetch_user(bot, decision.proposer_id)
        view = ConfirmSummaryView(decision.proposer_id)
        confirmation = await proposer.send(
            _format_draft(decision, points),
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        view.message = confirmation
    except discord.HTTPException:
        await save_summary(decision.id, points, "failed")
        logger.exception(
            "Could not send summary confirmation DM for decision %s.", decision.id
        )
        return

    timed_out = await view.wait()
    if timed_out or view.approved is False:
        await save_summary(decision.id, points, "discarded")
        return
    if view.approved is not True:
        await save_summary(decision.id, points, "failed")
        logger.error("Summary confirmation ended without a decision for %s.", decision.id)
        return

    destination_id = decision.thread_id or decision.channel_id
    if destination_id is None:
        await _fail_publication(bot, decision, points, "No summary publication channel is available.")
        return

    try:
        destination = bot.get_channel(destination_id)
        if destination is None:
            destination = await bot.fetch_channel(destination_id)
        if not isinstance(destination, discord.abc.Messageable):
            await _fail_publication(
                bot, decision, points, "The summary publication target cannot receive messages."
            )
            return
        await destination.send(
            _format_publication(decision, points),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException:
        await _fail_publication(
            bot, decision, points, "Discord rejected the summary publication request."
        )
        return

    await save_summary(decision.id, points, "published")


async def _fetch_user(bot: discord.Client, user_id: int) -> discord.User:
    user = bot.get_user(user_id)
    if user is None:
        user = await bot.fetch_user(user_id)
    return user


async def _notify_proposer(bot: discord.Client, proposer_id: int, message: str) -> None:
    try:
        proposer = await _fetch_user(bot, proposer_id)
        await proposer.send(message, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        logger.exception("Could not notify proposer %s about the summary failure.", proposer_id)


def _format_draft(decision: Decision, points: list[str]) -> str:
    return (
        f"**決定 #{decision.id} 摘要草稿**\n"
        f"{decision.question}\n\n"
        + "\n".join(f"• {point}" for point in points)
        + "\n\n請選擇是否發布。"
    )


def _format_publication(decision: Decision, points: list[str]) -> str:
    return (
        f"**決定 #{decision.id} 摘要**\n"
        f"{decision.question}\n\n"
        + "\n".join(f"• {point}" for point in points)
    )


async def _fail_publication(
    bot: discord.Client, decision: Decision, points: list[str], reason: str
) -> None:
    await save_summary(decision.id, points, "failed")
    logger.error("%s Decision ID: %s.", reason, decision.id)
    await _notify_proposer(bot, decision.proposer_id, "摘要已核准，但發布失敗。")
