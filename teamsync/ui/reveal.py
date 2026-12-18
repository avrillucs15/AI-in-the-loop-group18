"""揭曉相關顯示：揭曉結果（公開，只有人數與 AI 整理）與表決紀錄（點按鈕才看得到，含理由原文；匿名者只顯示「匿名」）。"""

from __future__ import annotations

import discord

from teamsync.models import Decision, Stance, StanceType

# 和表態表單用同一套文字；CP3 再搬到共用模組，避免兩份
STANCE_LABELS = {
    StanceType.SUPPORT: "支持",
    StanceType.RESERVED: "保留",
    StanceType.OPPOSE: "反對",
}
STANCE_ORDER = [StanceType.SUPPORT, StanceType.RESERVED, StanceType.OPPOSE]
REASON_STANCES = [StanceType.RESERVED, StanceType.OPPOSE]   # 有理由、要列出來的立場
ANONYMOUS_NAME = "匿名"

# Discord embed 的長度上限
TITLE_LIMIT = 256
FIELD_NAME_LIMIT = 256
FIELD_VALUE_LIMIT = 1024
MAX_FIELDS = 25
EMBED_TOTAL_LIMIT = 6000      # 標題、說明、所有欄位名稱與內容、footer 加起來
CONTINUED = "（續）"
OVERFLOW_FOOTER = "部分理由因 Discord 長度限制未顯示，完整內容仍保存在資料庫。"

# 揭曉結果（公開）用的文字
AI_FIELD_NAME = "顧慮重點（AI 整理）"
RECORD_HINT = "完整意見原文請按下方「看表決紀錄」。"
SUMMARY_UNAVAILABLE = "AI 整理暫時無法使用，請按「看表決紀錄」查看意見原文。"
NO_CONCERNS = "沒有需要整理的保留或反對意見。"


def tally(decision: Decision, stances: list[Stance]) -> dict[int, dict[StanceType, int]]:
    """{選項 id: {立場: 人數}}；每個選項的三種立場都從 0 開始，沒人選的也會出現。"""
    counts = {o.id: {t: 0 for t in STANCE_ORDER} for o in decision.options}
    for s in stances:
        if s.option_id in counts:          # 不屬於這個決定的選項就略過
            counts[s.option_id][s.stance] += 1
    return counts

def count_line(c: dict[StanceType, int]) -> str:
    """一個選項的人數：「支持 x｜保留 y｜反對 z」。揭曉結果和表決紀錄共用。"""
    return "｜".join(f"{STANCE_LABELS[t]} {c[t]}" for t in STANCE_ORDER)

def author_name(stance: Stance, names: dict[int, str]) -> str:
    """匿名一律顯示「匿名」，就算 names 裡剛好有這個人的名字也不用。"""
    if stance.anonymous:
        return ANONYMOUS_NAME
    return names.get(stance.user_id, f"<@{stance.user_id}>")


def reason_lines(option_id: int, stances: list[Stance], names: dict[int, str]) -> list[str]:
    """某個選項的保留／反對理由，一則一行。

    排序只看「立場、理由文字」，不看表態時間或使用者：
    依時間排的話，重新表態的人會排到最後，匿名者可能因此被猜出來。
    """
    items = [s for s in stances
             if s.option_id == option_id and s.stance in REASON_STANCES and s.reason]
    items.sort(key=lambda s: (REASON_STANCES.index(s.stance), s.reason))
    return [f"・{STANCE_LABELS[s.stance]}｜{author_name(s, names)}：{s.reason}" for s in items]


def clip(text: str, limit: int) -> str:
    """超過 limit 就截斷並加上「…」（確保在 Discord 發送訊息不會失敗）"""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def pack_lines(lines: list[str], limit: int = FIELD_VALUE_LIMIT) -> list[str]:
    """把多行文字分裝成好幾塊，每塊不超過 limit 字；一行不會被拆到兩塊。

    一則理由最多 300 字（表單限制），所以一行一定放得進一塊；
    萬一有超長的一行（例如資料庫被手動改過），才截斷那一行。
    """
    chunks: list[str] = []
    current = ""
    for line in lines:
        line = clip(line, limit)
        if current and len(current) + 1 + len(line) > limit:   # +1 是換行字元
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def option_fields(option_name: str, count_line: str, lines: list[str]) -> list[tuple[str, str]]:
    """一個選項的所有欄位：第一欄是人數加理由，放不下的理由接到「（續）」欄位。"""
    chunks = pack_lines([count_line] + lines)
    first = clip(option_name, FIELD_NAME_LIMIT)
    continued = clip(option_name, FIELD_NAME_LIMIT - len(CONTINUED)) + CONTINUED
    return [(first if i == 0 else continued, chunk) for i, chunk in enumerate(chunks)]


def build_reveal_embed(decision: Decision, stances: list[Stance],
                       summary_points: list[str] | None) -> discord.Embed:
    """揭曉結果（公開）：每個選項的三種立場人數，加上 AI 整理的顧慮重點。

    不放理由原文，也不放任何人的名字（所以不需要 names 參數）；原文在表決紀錄。
    summary_points：None = AI 失敗或還沒整理好；[] = 沒有保留／反對意見；其他 = 重點清單。
    """
    counts = tally(decision, stances)
    responders = len({s.user_id for s in stances})
    if responders:
        description = f"共 {responders} 人表態。{RECORD_HINT}"
    else:
        description = "還沒有人表態。"
    title = clip(f"決定 #{decision.id} 揭曉：{decision.question}", TITLE_LIMIT)
    embed = discord.Embed(title=title, description=description)
    for o in decision.options:
        embed.add_field(name=clip(f"{o.label}. {o.text}", FIELD_NAME_LIMIT),
                        value=count_line(counts[o.id]), inline=False)
    if summary_points is None:
        chunks = [SUMMARY_UNAVAILABLE]
    elif not summary_points:
        chunks = [NO_CONCERNS]
    else:
        chunks = pack_lines([f"・{p}" for p in summary_points])
    for i, chunk in enumerate(chunks):
        name = AI_FIELD_NAME if i == 0 else AI_FIELD_NAME + CONTINUED
        embed.add_field(name=name, value=chunk, inline=False)
    return embed


def build_record_embed(decision: Decision, stances: list[Stance], names: dict[int, str]) -> discord.Embed:
    """表決紀錄：點「看表決紀錄」時只給點擊的人看。每個選項一欄，寫出三種立場人數，下面列出保留／反對理由。

    理由太多放不進一欄時，接到同一選項的「（續）」欄位，每則理由都完整顯示。
    只有整則訊息超過 Discord 上限（25 欄、6000 字）時才會省略，並在 footer 註明。
    """
    counts = tally(decision, stances)
    responders = len({s.user_id for s in stances})

    if responders:
        description = f"共 {responders} 人表態。以下列出各選項的立場人數與保留／反對的理由，匿名表態不顯示身份。"
    else:
        description = "還沒有人表態。"
    title = clip(f"決定 #{decision.id} 表決紀錄：{decision.question}", TITLE_LIMIT)
    embed = discord.Embed(title=title, description=description)

    per_option = []   # 每個選項：(只有人數的最小欄位, 完整的所有欄位)
    for o in decision.options:
        line = count_line(counts[o.id])
        fields = option_fields(f"{o.label}. {o.text}", line, reason_lines(o.id, stances, names))
        per_option.append(((fields[0][0], line), fields))

    # ---------- 把欄位放進卡片，並處理 Discord 的長度上限 ----------
    # Discord 規定一則 embed 最多 25 個欄位、所有文字加起來最多 6000 字；
    # 只要超過，整則訊息會發送失敗，/reveal 就揭曉不了。
    #
    # 正常情況（3 個選項、理由最多 300 字、4–5 人）不會超過，下面的檢查都會通過，
    # 等於「每個選項的每個欄位都放進卡片」。
    #
    # 只有內容太多時才會用到以下處理：
    #   1. budget 記錄還剩多少字可以用（先扣掉標題、說明，並預留 footer 的位置）
    #   2. 放每個選項之前，先替後面的選項預留「只有人數」那一欄的空間，
    #      避免前面的選項把空間用完，後面的選項連人數都看不到
    #   3. 放不下時：如果是該選項的第一欄，改放只有人數的版本；
    #      這個選項剩下的「（續）」欄位不放，接著處理下一個選項
    #   4. 有任何內容沒放進去，就在 footer 註明，提醒完整內容仍在資料庫
    budget = EMBED_TOTAL_LIMIT - len(title) - len(description) - len(OVERFLOW_FOOTER)
    overflow = False
    for i, (minimal, fields) in enumerate(per_option):
        # 替後面的選項預留「人數那一欄」的空間，確保每個選項至少看得到人數
        later = [m for m, _ in per_option[i + 1:]]
        reserve_chars = sum(len(n) + len(v) for n, v in later)
        for j, (name, value) in enumerate(fields):
            size = len(name) + len(value)
            if len(embed.fields) + 1 + len(later) > MAX_FIELDS or size + reserve_chars > budget:
                overflow = True
                if j == 0:                        # 連第一欄都放不下：至少放人數
                    name, value = minimal
                    embed.add_field(name=name, value=value, inline=False)
                    budget -= len(name) + len(value)
                break                             # 這個選項剩下的「續」欄位不放
            embed.add_field(name=name, value=value, inline=False)
            budget -= size
    if overflow:
        embed.set_footer(text=OVERFLOW_FOOTER)
    return embed
