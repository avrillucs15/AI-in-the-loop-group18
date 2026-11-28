"""表態表單：每個選項一個立場選單、具名選單、送出鈕；有保留／反對時彈出理由表單。"""

from __future__ import annotations

import logging

import discord

from teamsync.db.decisions import CLOSED_MESSAGE, get_decision, is_open
from teamsync.db.stances import get_stances, save_stances
from teamsync.models import Decision, Option, Stance, StanceType
from teamsync.ui.progress import refresh_progress

log = logging.getLogger(__name__)

STANCE_BUTTON_PREFIX = "stance:"
# 表單內元件的 custom_id 前綴；不能以 "stance:" 開頭，否則會被 decide.py 的 on_interaction 誤接
FORM_PREFIX = "sform:"

MAX_OPTIONS = 3            # 3 個立場選單 + 具名選單 + 送出鈕 = Discord 一則訊息最多 5 列
REASON_MAX_LENGTH = 300
FORM_TIMEOUT = 600         # 秒；需小於 interaction token 的 15 分鐘，逾時才能改寫訊息

STANCE_LABELS = {
    StanceType.SUPPORT: "支持",
    StanceType.RESERVED: "有保留",
    StanceType.OPPOSE: "反對",
}
NEEDS_REASON = {StanceType.RESERVED, StanceType.OPPOSE}


class StanceFormError(ValueError):
    """表單內容不完整；訊息可以直接顯示給使用者。"""


# ---------- 純函式（有 pytest） ----------

def options_needing_reason(decision: Decision, choices: dict[int, StanceType]) -> list[Option]:
    return [o for o in decision.options if choices.get(o.id) in NEEDS_REASON]


def build_stances(user_id: int, decision: Decision, choices: dict[int, StanceType],
                  reasons: dict[int, str], anonymous: bool) -> list[Stance]:
    """把表單內容轉成要存的 Stance；每個選項都要選，有保留／反對必須寫理由。"""
    missing = [o.label for o in decision.options if o.id not in choices]
    if missing:
        raise StanceFormError(f"還沒選擇立場：{'、'.join(missing)}")

    result = []
    for o in decision.options:
        stance = choices[o.id]
        reason = (reasons.get(o.id) or "").strip()
        if stance in NEEDS_REASON:
            if not reason:
                raise StanceFormError(f"選項 {o.label} 選了「{STANCE_LABELS[stance]}」，請填寫理由。")
            if len(reason) > REASON_MAX_LENGTH:
                raise StanceFormError(f"選項 {o.label} 的理由超過 {REASON_MAX_LENGTH} 字。")
        else:
            reason = ""  # 支持不需要理由，也不保留舊理由
        result.append(Stance(user_id=user_id, option_id=o.id, stance=stance,
                             reason=reason or None, anonymous=anonymous))
    return result


def format_summary(decision: Decision, stances: list[Stance]) -> str:
    by_id = {o.id: o for o in decision.options}
    mode = "匿名" if stances and stances[0].anonymous else "具名"
    lines = [f"已記錄你在決定 #{decision.id} 的表態（{mode}）："]
    for s in stances:
        o = by_id[s.option_id]
        line = f"- {o.label}. {o.text}：{STANCE_LABELS[s.stance]}"
        if s.reason:
            line += f"（理由：{s.reason}）"
        lines.append(line)
    lines.append("揭曉前都可以再按一次「表態」修改，會覆蓋這次的內容。")
    return "\n".join(lines)


# ---------- Discord 元件 ----------

class OptionSelect(discord.ui.Select):
    def __init__(self, decision_id: int, option: Option, current: StanceType | None, row: int):
        super().__init__(
            custom_id=f"{FORM_PREFIX}{decision_id}:opt:{option.id}",
            placeholder=f"{option.label}. {option.text}"[:150],
            min_values=1, max_values=1, row=row,
            options=[
                discord.SelectOption(label=f"{option.label}：{STANCE_LABELS[t]}", value=t.value,
                                     description=option.text[:100], default=(t is current))
                for t in StanceType
            ],
        )
        self.option_id = option.id

    async def callback(self, interaction: discord.Interaction):
        self.view.choices[self.option_id] = StanceType(self.values[0])
        for opt in self.options:
            opt.default = opt.value == self.values[0]
        await interaction.response.defer()


class AnonymitySelect(discord.ui.Select):
    def __init__(self, decision_id: int, anonymous: bool, row: int):
        super().__init__(
            custom_id=f"{FORM_PREFIX}{decision_id}:anon",
            min_values=1, max_values=1, row=row,
            options=[
                discord.SelectOption(label="匿名（揭曉時不顯示你的名字）", value="anon", default=anonymous),
                discord.SelectOption(label="具名（揭曉時顯示你的名字）", value="named", default=not anonymous),
            ],
        )

    async def callback(self, interaction: discord.Interaction):
        self.view.anonymous = self.values[0] == "anon"
        for opt in self.options:
            opt.default = opt.value == self.values[0]
        await interaction.response.defer()


class SubmitButton(discord.ui.Button):
    def __init__(self, decision_id: int, row: int):
        super().__init__(label="送出", style=discord.ButtonStyle.success,
                         custom_id=f"{FORM_PREFIX}{decision_id}:submit", row=row)

    async def callback(self, interaction: discord.Interaction):
        form: StanceFormView = self.view
        missing = [o.label for o in form.decision.options if o.id not in form.choices]
        if missing:
            await interaction.response.send_message(
                f"請先替每個選項選擇立場（還沒選：{'、'.join(missing)}）。", ephemeral=True)
            return
        need = options_needing_reason(form.decision, form.choices)
        if need:
            await interaction.response.send_modal(ReasonModal(form, need))
            return
        await form.finish(interaction)


class ReasonModal(discord.ui.Modal):
    def __init__(self, form: StanceFormView, options: list[Option]):
        super().__init__(title="請填寫理由", timeout=FORM_TIMEOUT)
        self.form = form
        self.inputs: dict[int, discord.ui.TextInput] = {}
        for o in options:
            stance = form.choices[o.id]
            field = discord.ui.TextInput(
                label=f"{o.label}（{STANCE_LABELS[stance]}）{o.text}"[:45],
                style=discord.TextStyle.paragraph,
                placeholder=f"為什麼{STANCE_LABELS[stance]}？會在揭曉時顯示"[:100],
                default=form.reasons.get(o.id),
                required=True, max_length=REASON_MAX_LENGTH,
            )
            self.add_item(field)
            self.inputs[o.id] = field

    async def on_submit(self, interaction: discord.Interaction):
        self.form.reasons.update({oid: f.value for oid, f in self.inputs.items()})
        await self.form.finish(interaction)


class StanceFormView(discord.ui.View):
    """只有表態者看得到的表單；內容暫存在這個物件，送出時才寫進資料庫。"""

    def __init__(self, decision: Decision, user_id: int, previous: list[Stance]):
        super().__init__(timeout=FORM_TIMEOUT)
        self.decision = decision
        self.user_id = user_id
        option_ids = {o.id for o in decision.options}
        prev = [s for s in previous if s.option_id in option_ids]
        self.choices: dict[int, StanceType] = {s.option_id: s.stance for s in prev}
        self.reasons: dict[int, str] = {s.option_id: s.reason for s in prev if s.reason}
        self.anonymous: bool = prev[0].anonymous if prev else True
        self.origin: discord.Interaction | None = None

        for row, option in enumerate(decision.options):
            self.add_item(OptionSelect(decision.id, option, self.choices.get(option.id), row))
        self.add_item(AnonymitySelect(decision.id, self.anonymous, row=len(decision.options)))
        self.add_item(SubmitButton(decision.id, row=len(decision.options) + 1))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id

    async def finish(self, interaction: discord.Interaction) -> None:
        try:
            stances = build_stances(self.user_id, self.decision, self.choices, self.reasons, self.anonymous)
        except StanceFormError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return

        latest = await get_decision(self.decision.id)
        if latest is None or not is_open(latest):
            self.stop()
            await interaction.response.edit_message(content=CLOSED_MESSAGE, view=None)
            return

        await save_stances(self.decision.id, self.user_id, stances)
        self.stop()
        await interaction.response.edit_message(content=format_summary(self.decision, stances), view=None)

        try:
            await refresh_progress(interaction.client, latest)
        except Exception:  # 表態人數更新失敗不影響已存好的表態
            log.exception("refresh_progress failed for decision %s", self.decision.id)

    async def on_timeout(self) -> None:
        if self.origin is None:
            return
        try:
            await self.origin.edit_original_response(content="表單已逾時，請重新按「表態」。", view=None)
        except discord.HTTPException:
            pass


def make_stance_view(decision_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="表態", style=discord.ButtonStyle.primary,
                                    custom_id=f"{STANCE_BUTTON_PREFIX}{decision_id}"))
    return view


async def handle_stance_click(interaction: discord.Interaction, decision_id: int) -> None:
    decision = await get_decision(decision_id)
    if decision is None:
        await interaction.response.send_message("找不到這個決定。", ephemeral=True)
        return
    if not is_open(decision):
        await interaction.response.send_message(CLOSED_MESSAGE, ephemeral=True)
        return
    if not decision.options or len(decision.options) > MAX_OPTIONS:
        await interaction.response.send_message(f"這個決定的選項數不符（需 1–{MAX_OPTIONS} 個），無法表態。",
                                                ephemeral=True)
        return

    previous = [s for s in await get_stances(decision_id) if s.user_id == interaction.user.id]
    view = StanceFormView(decision, interaction.user.id, previous)
    intro = [f"**決定 #{decision.id}：{decision.question}**",
             "替每個選項選擇立場；選「有保留」或「反對」時，按送出後要填寫理由。"]
    if previous:
        intro.append("你已經表態過，下面是上一次的選擇；送出後會覆蓋。")
    await interaction.response.send_message("\n".join(intro), view=view, ephemeral=True)
    view.origin = interaction
