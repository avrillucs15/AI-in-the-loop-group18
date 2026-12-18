import json
import logging
import os
from pathlib import Path

from anthropic import APIError, AsyncAnthropic
from dotenv import load_dotenv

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


def concerns_from_stances(decision: Decision, stances: list[Stance]) -> list[Concern]:
    """只取有寫理由的保留／反對意見；送給 AI 的只有選項代號、立場與理由，不含使用者 ID 或名字。"""
    labels = {option.id: option.label for option in decision.options}
    return [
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


async def summarize_stances(decision: Decision, stances: list[Stance]) -> list[str] | None:
    """揭曉時呼叫：回傳要放進揭曉結果的 AI 重點。

    [] = 沒有實質顧慮：沒有保留／反對理由（不呼叫 API），或 AI 依 system prompt 判斷理由都不具體（回傳空陣列）；
    None = AI 呼叫失敗；其他 = 重點清單。
    不會拋出 SummarizerError；存檔由呼叫端在揭曉訊息發出後處理。
    """
    concerns = concerns_from_stances(decision, stances)
    if not concerns:
        return []
    try:
        points = await summarize(decision.question, decision.options, concerns)
    except SummarizerError:
        logger.exception("Could not generate summary for decision %s.", decision.id)
        return None
    if not points:
        # system prompt 規定「若所有留言都沒有實質顧慮，輸出空陣列」，這是正常結果，不是失敗（#17）
        logger.info("Summary found no substantive concerns for decision %s.", decision.id)
    return points
