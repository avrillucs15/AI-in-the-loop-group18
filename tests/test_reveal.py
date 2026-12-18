import json
from datetime import datetime, timezone

from teamsync.models import Decision, Option, Stance, StanceType
from teamsync.ui.reveal import AI_FIELD_NAME, FIELD_VALUE_LIMIT, build_record_embeds, build_reveal_embed, count_line, EMBED_TOTAL_LIMIT, MAX_FIELDS, NO_CONCERNS, reason_lines, SUMMARY_TRUNCATED, SUMMARY_UNAVAILABLE, tally

S, R, O = StanceType.SUPPORT, StanceType.RESERVED, StanceType.OPPOSE
ANON_ID, NAMED_ID = 111111111111, 222222222222

def make_decision() -> Decision:
    return Decision(id=5, proposer_id=99, question="期末要做到什麼程度？",
                    deadline=datetime.now(timezone.utc), status="revealed",
                    options=[Option(11, "A", "過關就好"), Option(12, "B", "可以 demo")])


def embed_text(embed) -> str:
    """把 embed 的所有文字（標題、說明、欄位）串成一個字串，方便檢查有沒有洩漏身份。"""
    return json.dumps(embed.to_dict(), ensure_ascii=False)


def sample_stances() -> list[Stance]:
    return [
        Stance(ANON_ID, 11, O, "時間不夠", anonymous=True),
        Stance(ANON_ID, 12, S, None, anonymous=True),
        Stance(NAMED_ID, 11, R, "想放作品集", anonymous=False),
        Stance(NAMED_ID, 12, S, None, anonymous=False),
    ]


# ---------- tally ----------

def test_tally_counts_each_stance_per_option():
    counts = tally(make_decision(), sample_stances())
    assert counts == {11: {S: 0, R: 1, O: 1}, 12: {S: 2, R: 0, O: 0}}


def test_tally_starts_from_zero_and_ignores_unknown_option():
    counts = tally(make_decision(), [Stance(1, 999, S)])
    assert counts == {11: {S: 0, R: 0, O: 0}, 12: {S: 0, R: 0, O: 0}}


def test_count_line_format():
    c = {StanceType.SUPPORT: 2, StanceType.RESERVED: 0, StanceType.OPPOSE: 1}
    assert count_line(c) == "支持 2｜保留 0｜反對 1"


# ---------- 匿名／具名（Issue #4） ----------

def test_anonymous_reason_hides_identity():
    names = {NAMED_ID: "小明", ANON_ID: "不該出現的名字"}   # 就算傳了匿名者的名字也不能用
    text = embed_text(build_record_embeds(make_decision(), sample_stances(), names)[0])
    assert "匿名：時間不夠" in text
    assert "不該出現的名字" not in text
    assert str(ANON_ID) not in text           # 沒有 ID，也就沒有 <@ID> mention


def test_named_reason_shows_name():
    text = embed_text(build_record_embeds(make_decision(), sample_stances(), {NAMED_ID: "小明"})[0])
    assert "小明：想放作品集" in text


def test_named_without_name_falls_back_to_mention():
    lines = reason_lines(11, sample_stances(), {})
    assert f"・保留｜<@{NAMED_ID}>：想放作品集" in lines
    assert "・反對｜匿名：時間不夠" in lines


# ---------- 顯示內容 ----------

def test_embed_shows_counts_for_every_option():
    embed = build_record_embeds(make_decision(), sample_stances(), {NAMED_ID: "小明"})[0]
    assert embed.title == "決定 #5 表決紀錄：期末要做到什麼程度？"
    assert "共 2 人表態" in embed.description
    assert [f.name for f in embed.fields] == ["A. 過關就好", "B. 可以 demo"]
    assert embed.fields[0].value.startswith("支持 0｜保留 1｜反對 1")
    assert embed.fields[1].value == "支持 2｜保留 0｜反對 0"     # 沒有理由就不多加行


def test_reason_order_does_not_depend_on_submit_order():
    stances = [
        Stance(1, 11, O, "理由2", anonymous=True),
        Stance(2, 11, R, "理由1", anonymous=True),
        Stance(3, 11, O, "理由1", anonymous=True),
    ]
    expected = ["・保留｜匿名：理由1", "・反對｜匿名：理由1", "・反對｜匿名：理由2"]
    assert reason_lines(11, stances, {}) == expected
    assert reason_lines(11, list(reversed(stances)), {}) == expected


def test_no_stances():
    embed = build_record_embeds(make_decision(), [], {})[0]
    assert embed.description == "還沒有人表態。"
    assert all(f.value == "支持 0｜保留 0｜反對 0" for f in embed.fields)


def test_long_reasons_continue_in_next_field_without_clipping():
    # 5 則 300 字的理由，一欄（1024 字）放不下
    reasons = [f"{i}" + "很長的理由" * 59 + "完" for i in range(5)]
    stances = [Stance(i, 11, O, r, anonymous=True) for i, r in enumerate(reasons)]
    embed = build_record_embeds(make_decision(), stances, {})[0]

    a_fields = [f for f in embed.fields if f.name.startswith("A. 過關就好")]
    assert len(a_fields) > 1
    assert a_fields[0].name == "A. 過關就好"
    assert all(f.name == "A. 過關就好（續）" for f in a_fields[1:])
    assert all(len(f.value) <= FIELD_VALUE_LIMIT for f in embed.fields)

    shown = "\n".join(f.value for f in a_fields)
    assert all(f"・反對｜匿名：{r}" in shown for r in reasons)    # 每則理由都完整出現
    assert "…" not in shown
    assert embed.fields[-1].name == "B. 可以 demo"               # 下一個選項接在後面
    assert embed.footer.text is None


def test_too_much_text_splits_into_several_embeds():
    stances = [Stance(i, opt, O, f"{i}" + "很長的理由" * 59, anonymous=True)
               for i in range(20) for opt in (11, 12)]
    embeds = build_record_embeds(make_decision(), stances, {})
    assert len(embeds) > 1
    assert all(len(e) <= EMBED_TOTAL_LIMIT and len(e.fields) <= MAX_FIELDS for e in embeds)
    joined = "".join(embed_text(e) for e in embeds)
    assert all(s.reason in joined for s in stances if s.reason)   # 每則理由都在，沒有被省略


# ---------- 揭曉結果（公開） ----------

def test_reveal_shows_counts_but_no_reasons_or_names():
    d, stances = make_decision(), sample_stances()
    text = embed_text(build_reveal_embed(d, stances, ["顧慮一"]))
    counts = tally(d, stances)
    for o in d.options:
        assert count_line(counts[o.id]) in text          # 每個選項都有人數
    assert "時間不夠" not in text and "想放作品集" not in text   # 沒有理由原文
    assert str(NAMED_ID) not in text and str(ANON_ID) not in text   # 沒有任何人的 ID


def test_reveal_summary_states():
    d, stances = make_decision(), sample_stances()
    assert SUMMARY_UNAVAILABLE in embed_text(build_reveal_embed(d, stances, None))
    assert NO_CONCERNS in embed_text(build_reveal_embed(d, stances, []))
    embed = build_reveal_embed(d, stances, ["顧慮一", "顧慮二"])
    ai = [f for f in embed.fields if f.name == AI_FIELD_NAME]
    assert len(ai) == 1 and ai[0].value == "・顧慮一\n・顧慮二"
    assert "AI 整理" in AI_FIELD_NAME                     # 規格要求要標示 AI 整理


def test_reveal_no_stances():
    embed = build_reveal_embed(make_decision(), [], [])
    assert embed.description == "還沒有人表態。"


def test_reveal_long_summary_continues_without_clipping():
    points = [f"{i}" + "顧" * 299 for i in range(5)]      # 5 點各 300 字，一欄放不下
    embed = build_reveal_embed(make_decision(), sample_stances(), points)
    ai = [f for f in embed.fields if f.name.startswith(AI_FIELD_NAME)]
    assert len(ai) > 1                                    # 有「（續）」欄
    assert all(len(f.value) <= FIELD_VALUE_LIMIT for f in ai)
    joined = "\n".join(f.value for f in ai)
    assert all(f"・{p}" in joined for p in points)        # 每一點都完整出現


def test_reveal_too_long_summary_stays_within_limit():
    points = [f"{i}" + "顧" * 299 for i in range(40)]      # 約 12000 字，超過 6000
    embed = build_reveal_embed(make_decision(), sample_stances(), points)
    assert len(embed) <= EMBED_TOTAL_LIMIT and len(embed.fields) <= MAX_FIELDS
    assert embed.footer.text == SUMMARY_TRUNCATED
    assert any(f.name == "B. 可以 demo" for f in embed.fields)   # 每個選項的人數都還在