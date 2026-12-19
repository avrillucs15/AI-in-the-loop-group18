"""表態表單：每個選項一個立場選單、具名選單、送出鈕；保留／反對時彈出理由表單。"""

from __future__ import annotations

import logging
import secrets

import discord

from teamsync.db.decisions import CLOSED_MESSAGE, get_decision, is_open
from teamsync.db.stances import get_stances, save_stances
from teamsync.models import Decision, Option, Stance, StanceType
from teamsync.ui.progress import refresh_progress

log = logging.getLogger(__name__)

# 討論串裡「表態」按鈕的 custom_id 前綴，格式為 "stance:<decision_id>"，由 decide.py 的 on_interaction 接手
STANCE_BUTTON_PREFIX = "stance:"
# 表單內元件的 custom_id 前綴；不能以 "stance:" 開頭，否則會被 decide.py 的 on_interaction 誤接。
# 完整格式為 "sform:<decision_id>:<nonce>:..."，nonce 每份表單不同：ephemeral 表單在 discord.py 裡
# 都登記在 message_id=None 底下，custom_id 若相同，後開的表單會蓋掉先開的，多人無法同時表態
FORM_PREFIX = "sform:"

MAX_OPTIONS = 3            # 3 個立場選單 + 具名選單 + 送出鈕 = Discord 一則訊息最多 5 列
REASON_MAX_LENGTH = 300    # 每個理由的字數上限，表單與 build_stances 都會檢查
FORM_TIMEOUT = 600         # 秒；需小於 interaction token 的 15 分鐘，逾時才能改寫訊息

STANCE_LABELS = {
    StanceType.SUPPORT: "支持",
    StanceType.RESERVED: "保留",
    StanceType.OPPOSE: "反對",
}
# 選了這些立場就必須填寫理由
NEEDS_REASON = {StanceType.RESERVED, StanceType.OPPOSE}


class StanceFormError(ValueError):
    """表單內容不完整；訊息可以直接顯示給使用者。"""


# ---------- 純函式（有 pytest） ----------

def options_needing_reason(decision: Decision, choices: dict[int, StanceType]) -> list[Option]:
    """回傳選了保留／反對、需要填理由的選項（依選項原本的順序）。"""
    return [o for o in decision.options if choices.get(o.id) in NEEDS_REASON]

def build_stances(user_id: int, decision: Decision, choices: dict[int, StanceType],
                  reasons: dict[int, str], anonymous: bool) -> list[Stance]:
    """把表單內容轉成要存的 Stance；每個選項都要選，保留／反對必須寫理由。"""
    missing = [o.label for o in decision.options if o.id not in choices]
    if missing:
        raise StanceFormError(f"還沒選擇立場：{'、'.join(missing)}")

    # 檢查使用者的理由是否符合要求（有沒有填、有沒有超過限制長度）
    result = []
    for o in decision.options:
        stance = choices[o.id]
        reason = (reasons.get(o.id) or "").strip() # 使用者的理由只填空白，會被當成沒填
        if stance in NEEDS_REASON:
            if not reason:
                raise StanceFormError(f"選項 {o.label} 選了「{STANCE_LABELS[stance]}」，請填寫理由。")
            if len(reason) > REASON_MAX_LENGTH:
                raise StanceFormError(f"選項 {o.label} 的理由超過 {REASON_MAX_LENGTH} 字。")
        else:
            reason = ""  # 支持不需要理由，也不保留舊理由
        # 空字串存成 None；同一次表態的每個選項共用同一個匿名設定
        result.append(Stance(user_id=user_id, option_id=o.id, stance=stance,
                             reason=reason or None, anonymous=anonymous))
    return result


def format_summary(decision: Decision, stances: list[Stance]) -> str:
    """送出成功後顯示給表態者的確認訊息，列出每個選項的立場與理由。"""
    by_id = {o.id: o for o in decision.options}
    # 同一次表態的匿名設定都一樣，看第一筆即可
    mode ="匿名" if stances and stances[0].anonymous else "具名"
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
    """單一選項的立場選單（支持／保留／反對），current 為上一次的選擇，用來預選。"""

    def __init__(self, decision_id: int, nonce: str, option: Option, current: StanceType | None, row: int):
        super().__init__(
            custom_id=f"{FORM_PREFIX}{decision_id}:{nonce}:opt:{option.id}",
            placeholder=f"{option.label}. {option.text}"[:150],  # Discord placeholder 上限 150 字
            min_values=1, max_values=1, row=row,
            options=[
                discord.SelectOption(label=f"{option.label}：{STANCE_LABELS[t]}", value=t.value,
                                     description=option.text[:100],  # description 上限 100 字
                                     default=(t is current))
                for t in StanceType
            ],
        )
        self.option_id = option.id

    async def callback(self, interaction: discord.Interaction):
        # 只暫存在 view 裡，按送出才寫進資料庫
        self.view.choices[self.option_id] = StanceType(self.values[0])
        # 同步 default，之後若重繪這個 view 才會保留目前的選擇
        for opt in self.options:
            opt.default = opt.value == self.values[0]
        await interaction.response.defer()  # 不需要回覆，但必須回應 interaction，否則 Discord 會顯示失敗


class AnonymitySelect(discord.ui.Select):
    """匿名／具名選單；套用到這次表態的所有選項。"""

    def __init__(self, decision_id: int, nonce: str, anonymous: bool, row: int):
        super().__init__(
            custom_id=f"{FORM_PREFIX}{decision_id}:{nonce}:anon",
            min_values=1, max_values=1, row=row,
            options=[
                discord.SelectOption(label="匿名（揭曉時不顯示你的名字）", value="anon", default=anonymous),
                discord.SelectOption(label="具名（揭曉時顯示你的名字）", value="named", default=not anonymous),
            ],
        )

    async def callback(self, interaction: discord.Interaction):
        self.view.anonymous = self.values[0] == "anon"
        for opt in self.options:  # 同 OptionSelect：同步 default
            opt.default = opt.value == self.values[0]
        await interaction.response.defer()


class SubmitButton(discord.ui.Button):
    """送出鈕：檢查是否每個選項都選了；有保留／反對就先彈出理由表單，否則直接送出。"""

    def __init__(self, decision_id: int, nonce: str, row: int):
        super().__init__(label="送出", style=discord.ButtonStyle.success,
                         custom_id=f"{FORM_PREFIX}{decision_id}:{nonce}:submit", row=row)

    async def callback(self, interaction: discord.Interaction):
        form: StanceFormView = self.view
        missing = [o.label for o in form.decision.options if o.id not in form.choices]
        if missing:
            await interaction.response.send_message(
                f"請先替每個選項選擇立場（還沒選：{'、'.join(missing)}）。", ephemeral=True)
            return
        need = options_needing_reason(form.decision, form.choices)
        if need:
            # 理由表單送出後由 ReasonModal.on_submit 呼叫 form.finish
            await interaction.response.send_modal(ReasonModal(form, need))
            return
        await form.finish(interaction)


class ReasonModal(discord.ui.Modal):
    """理由表單：每個選了保留／反對的選項一個文字欄，預填上一次的理由。

    Modal 最多 5 個欄位，MAX_OPTIONS = 3，所以不會超過。
    """

    def __init__(self, form: StanceFormView, options: list[Option]):
        super().__init__(title="請填寫理由", timeout=FORM_TIMEOUT)
        self.form = form
        self.inputs: dict[int, discord.ui.TextInput] = {}
        for o in options:
            stance = form.choices[o.id]
            field = discord.ui.TextInput(
                label=f"{o.label}（{STANCE_LABELS[stance]}）{o.text}"[:45],  # TextInput label 上限 45 字
                style=discord.TextStyle.paragraph,
                placeholder="請寫下你的理由，會在揭曉時顯示",
                default=form.reasons.get(o.id),
                required=True, max_length=REASON_MAX_LENGTH,
            )
            self.add_item(field)
            self.inputs[o.id] = field

    async def on_submit(self, interaction: discord.Interaction):
        # 先寫回 form.reasons：若 finish 驗證失敗，再按送出時會預填剛剛寫的理由
        self.form.reasons.update({oid: f.value for oid, f in self.inputs.items()})
        await self.form.finish(interaction)


class StanceFormView(discord.ui.View):
    """只有表態者看得到的表單；內容暫存在這個物件，送出時才寫進資料庫。"""

    def __init__(self, decision: Decision, user_id: int, previous: list[Stance]):
        super().__init__(timeout=FORM_TIMEOUT)
        self.decision = decision
        self.user_id = user_id
        # 用上一次的表態當預設值；忽略不屬於這個決定的選項
        option_ids = {o.id for o in decision.options}
        prev = [s for s in previous if s.option_id in option_ids]
        self.choices: dict[int, StanceType] = {s.option_id: s.stance for s in prev}
        self.reasons: dict[int, str] = {s.option_id: s.reason for s in prev if s.reason}
        self.anonymous: bool = prev[0].anonymous if prev else True  # 第一次表態預設匿名
        # 開啟表單的那次 interaction；逾時時用它改寫訊息，由 handle_stance_click 在送出後設定
        self.origin: discord.Interaction | None = None
        # 每份表單專屬的 custom_id 片段，避免多人（或同一人重開）的表單互相覆蓋，見 FORM_PREFIX 說明
        self.nonce = secrets.token_hex(4)

        # 版面：第 0..n-1 列為各選項的立場選單，接著是具名選單，最後一列是送出鈕
        for row, option in enumerate(decision.options):
            self.add_item(OptionSelect(decision.id, self.nonce, option, self.choices.get(option.id), row))
        self.add_item(AnonymitySelect(decision.id, self.nonce, self.anonymous, row=len(decision.options)))
        self.add_item(SubmitButton(decision.id, self.nonce, row=len(decision.options) + 1))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # 訊息是 ephemeral，理論上只有本人看得到；這裡再保險擋一次
        return interaction.user.id == self.user_id

    async def finish(self, interaction: discord.Interaction) -> None:
        """驗證並存檔，再把表單訊息換成確認摘要，最後更新討論串上的表態人數。"""

        # 用 build_stances() 檢查，例如理由只打空白鍵，Discord 擋不住，但 .strip() 之後變成空的，這裡就會擋下來，顯示錯誤
        try:
            stances = build_stances(self.user_id, self.decision, self.choices, self.reasons, self.anonymous)
        except StanceFormError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return

        # 表單開著的期間決定可能已揭曉或被刪除，存檔前重新讀一次，如果已揭曉，會不存檔直接關掉表單並告訴使用者表態已截止
        latest = await get_decision(self.decision.id)
        if latest is None or not is_open(latest):
            self.stop()
            await interaction.response.edit_message(content=CLOSED_MESSAGE, view=None)
            return

        await save_stances(self.decision.id, self.user_id, stances)  # 覆蓋這個人之前的表態
        self.stop()  # 停止 view，之後不會再觸發 on_timeout
        await interaction.response.edit_message(content=format_summary(self.decision, stances), view=None)

        try:
            await refresh_progress(interaction.client, latest)
        except Exception:  # 表態人數更新失敗不影響已存好的表態
            log.exception("refresh_progress failed for decision %s", self.decision.id)

    async def on_timeout(self) -> None:
        """逾時未送出：把表單換成提示訊息，避免使用者對著失效的元件操作。"""
        if self.origin is None:
            return
        try:
            await self.origin.edit_original_response(content="表單已逾時，請重新按「表態」。", view=None)
        except discord.HTTPException:  # 訊息已被關閉或 token 失效，忽略即可
            pass


def make_stance_view(decision_id: int) -> discord.ui.View:
    """討論串上的「表態」按鈕。

    timeout=None 加上固定 custom_id，bot 重啟後按鈕仍可用；
    點擊事件由 decide.py 的 on_interaction 依前綴轉給 handle_stance_click。
    """
    view =discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="表態", style=discord.ButtonStyle.primary,
                                    custom_id=f"{STANCE_BUTTON_PREFIX}{decision_id}"))
    return view


async def handle_stance_click(interaction: discord.Interaction, decision_id: int) -> None:
    """按下「表態」：檢查決定狀態後，送出只有本人看得到的表單（預填上一次的表態）。"""
    decision =await get_decision(decision_id)
    if decision is None:
        await interaction.response.send_message("找不到這個決定。", ephemeral=True)
        return
    if not is_open(decision):
        await interaction.response.send_message(CLOSED_MESSAGE, ephemeral=True)
        return
    # 選項超過 MAX_OPTIONS 會超出一則訊息 5 列元件的上限
    if not decision.options or len(decision.options) > MAX_OPTIONS:
        await interaction.response.send_message(f"這個決定的選項數不符（需 1–{MAX_OPTIONS} 個），無法表態。",
                                                ephemeral=True)
        return

    previous = [s for s in await get_stances(decision_id) if s.user_id == interaction.user.id]
    view = StanceFormView(decision, interaction.user.id, previous)
    intro = [f"**決定 #{decision.id}：{decision.question}**",
             "替每個選項選擇立場；選「保留」或「反對」時，按送出後要填寫理由。"]
    if previous:
        intro.append("你已經表態過，下面是上一次的選擇；送出後會覆蓋。")
    await interaction.response.send_message("\n".join(intro), view=view, ephemeral=True)
    view.origin = interaction  # 給 on_timeout 改寫這則 ephemeral 訊息用
