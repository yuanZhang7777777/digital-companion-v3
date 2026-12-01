"""提示拼装：顺序、不编造指令、预算裁剪。"""

from companion.db.models import (
    LifeEvent,
    Message,
    Persona,
    PersonaTrait,
    StyleExemplar,
    TraitKind,
)
from companion.persona import prompt as P
from companion.persona.honesty import RetrievedContext, Tier
from companion.persona.prompt import SYSTEM_PREFIX, build_messages


def _persona() -> Persona:
    return Persona(
        id="p1",
        name="外婆",
        relation_to_user="外婆",
        call_user_as="小宝",
        hometown="苏州",
    )


def _traits() -> list[PersonaTrait]:
    return [
        PersonaTrait(persona_id="p1", kind=TraitKind.BEHAVIOR, text="先沉默一下再说慢慢来"),
        PersonaTrait(persona_id="p1", kind=TraitKind.NEVER_SAY, text="不会说“你应该”"),
        PersonaTrait(persona_id="p1", kind=TraitKind.CATCHPHRASE, text="哎哟喂"),
        PersonaTrait(
            persona_id="p1", kind=TraitKind.BEHAVIOR, text="未确认的条目", confirmed=False
        ),
    ]


def _msg(role: str, content: str) -> Message:
    return Message(conversation_id="c", role=role, content=content)


def _joined(messages: list[dict]) -> str:
    return "\n".join(m["content"] for m in messages)


def test_system_prefix_forbids_fabrication():
    assert "严禁捏造" in SYSTEM_PREFIX
    for word in ("经历", "日期", "人名", "地点"):
        assert word in SYSTEM_PREFIX
    assert "不记得" in SYSTEM_PREFIX
    assert "不得挽留" in SYSTEM_PREFIX


def test_message_order():
    """稳定前缀 -> 身份卡 -> 摘要 -> 最近消息 -> 检索块 -> 模式指令 -> 当前输入。"""
    ctx = RetrievedContext(
        events=[
            LifeEvent(
                persona_id="p1", summary="在苏州织过丝绸", source_type="user_told", confirmed=True
            )
        ],
        exemplars=[StyleExemplar(persona_id="p1", text="吃饱了没")],
    )
    msgs = build_messages(
        _persona(),
        _traits(),
        ctx,
        "上次聊到她的花园",
        [_msg("user", "外婆在吗"), _msg("assistant", "在呢")],
        "最近有点累",
        "低落",
        Tier.FACT,
    )
    roles = [m["role"] for m in msgs]
    assert roles == ["system", "system", "system", "user", "assistant", "system", "system", "user"]
    assert msgs[0]["content"] == SYSTEM_PREFIX
    assert "【身份卡】" in msgs[1]["content"] and "小宝" in msgs[1]["content"]
    assert "上次聊到她的花园" in msgs[2]["content"]
    assert "在苏州织过丝绸" in msgs[5]["content"] and "吃饱了没" in msgs[5]["content"]
    assert "低落" in msgs[6]["content"]
    assert msgs[-1] == {"role": "user", "content": "最近有点累"}


def test_traits_grouped_and_unconfirmed_excluded():
    msgs = build_messages(
        _persona(), _traits(), RetrievedContext(), None, [], "hi", None, Tier.FACT
    )
    card = msgs[1]["content"]
    assert "先沉默一下再说慢慢来" in card
    assert "不会说“你应该”" in card
    assert "哎哟喂" in card
    assert "未确认的条目" not in card
    assert card.index("行为习惯") < card.index("口头禅") < card.index("绝不会说")


def test_blank_mode_appends_instruction_and_hides_experiences():
    # 即便误带了推断条目，空白档也不应把它放进 prompt
    ctx = RetrievedContext(
        events=[
            LifeEvent(persona_id="p1", summary="八成在上海当过学徒", source_type="llm_inferred")
        ]
    )
    msgs = build_messages(
        _persona(), _traits(), ctx, None, [], "你二十岁那年在哪？", None, Tier.BLANK
    )
    assert "上海当过学徒" not in _joined(msgs)
    tail = msgs[-2]
    assert tail["role"] == "system"
    assert "记不清" in tail["content"] and "反问" in tail["content"]
    assert "绝对不得给出任何具体的经历" in tail["content"]


def test_inferred_mode_instruction_and_marking():
    ctx = RetrievedContext(
        events=[
            LifeEvent(persona_id="p1", summary="好像在上海当过学徒", source_type="llm_inferred")
        ]
    )
    msgs = build_messages(_persona(), [], ctx, None, [], "你以前做过什么", None, Tier.INFERRED)
    assert "不确定语气" in msgs[-2]["content"]
    block = msgs[-3]["content"]
    line = next(x for x in block.splitlines() if "上海当过学徒" in x)
    assert "不确定" in line
    assert block.index("【推断") < block.index("上海当过学徒")


def test_fact_mode_drops_inferred_entries():
    ctx = RetrievedContext(
        events=[LifeEvent(persona_id="p1", summary="可能去过北京", source_type="llm_inferred")]
    )
    msgs = build_messages(_persona(), [], ctx, None, [], "吃了吗", None, Tier.FACT)
    assert "可能去过北京" not in _joined(msgs)


def test_events_trimmed_by_importance_when_over_budget(monkeypatch):
    monkeypatch.setattr(P, "EVENTS_BUDGET_CHARS", 60)
    evs = [
        LifeEvent(persona_id="p1", summary="甲" * 30, importance=2, source_type="user_told"),
        LifeEvent(persona_id="p1", summary="乙" * 30, importance=5, source_type="user_told"),
        LifeEvent(persona_id="p1", summary="丙" * 30, importance=4, source_type="user_told"),
    ]
    kept = P.trim_context(RetrievedContext(events=evs)).events
    assert [e.summary[0] for e in kept] == ["乙", "丙"]


def test_count_caps():
    ctx = RetrievedContext(
        events=[LifeEvent(persona_id="p1", summary=f"事件{i}") for i in range(9)],
        exemplars=[StyleExemplar(persona_id="p1", text=f"例句{i}") for i in range(9)],
    )
    trimmed = P.trim_context(ctx)
    assert len(trimmed.events) == 5
    assert len(trimmed.exemplars) == 6


def test_build_messages_does_not_mutate_orm_objects():
    long_text = "很长的内容" * 100
    ev = LifeEvent(persona_id="p1", summary=long_text, source_type="user_told")
    build_messages(_persona(), [], RetrievedContext(events=[ev]), None, [], "hi", None, Tier.FACT)
    assert ev.summary == long_text


def test_recent_messages_dedupe_and_cap():
    recent = [
        _msg("user", f"u{i}") if i % 2 == 0 else _msg("assistant", f"a{i}") for i in range(30)
    ]
    recent.append(_msg("user", "当前输入"))
    msgs = build_messages(
        _persona(), [], RetrievedContext(), None, recent, "当前输入", None, Tier.FACT
    )
    history = [m for m in msgs if m["role"] in ("user", "assistant")]
    assert len(history) == P.RECENT_MAX_MESSAGES + 1
    assert history[-1]["content"] == "当前输入"
    assert [m["content"] for m in history].count("当前输入") == 1


def test_no_emotion_line_when_absent():
    msgs = build_messages(_persona(), [], RetrievedContext(), None, [], "hi", None, Tier.FACT)
    assert "用户当前情绪" not in _joined(msgs)


def _fact_event(summary: str, **kw) -> LifeEvent:
    return LifeEvent(
        persona_id="p1", summary=summary, source_type="user_told", confirmed=True, **kw
    )


def test_retrieval_block_is_right_before_tail_and_prefix_is_stable():
    """检索块紧贴末尾：历史消息之后才是每轮变化的内容，前缀与身份卡不随检索变化。"""
    recent = [_msg("user", "u"), _msg("assistant", "a")]
    a = build_messages(
        _persona(), _traits(), RetrievedContext(), "摘要", recent, "q", None, Tier.FACT
    )
    ctx = RetrievedContext(events=[_fact_event("在苏州织过丝绸")])
    b = build_messages(_persona(), _traits(), ctx, "摘要", recent, "q", None, Tier.FACT)
    assert a[:5] == b[:5]  # 前缀、身份卡、摘要、历史完全一致
    assert "【检索到的档案资料" in b[5]["content"]
    assert b[-1]["role"] == "user" and b[-2]["role"] == "system"


def test_trait_order_is_stable_regardless_of_query_order():
    traits = _traits()
    a = P.render_persona_card(_persona(), traits)
    b = P.render_persona_card(_persona(), list(reversed(traits)))
    assert a == b


def test_no_fabrication_constraint_survives_budget_trimming(monkeypatch):
    """预算裁剪只作用于动态资料；禁止捏造的前缀与模式指令永不丢失。"""
    for name in (
        "EVENTS_BUDGET_CHARS",
        "REL_BUDGET_CHARS",
        "FACTS_BUDGET_CHARS",
        "EXEMPLARS_BUDGET_CHARS",
        "RECENT_BUDGET_CHARS",
        "SUMMARY_MAX_CHARS",
    ):
        monkeypatch.setattr(P, name, 1)
    ctx = RetrievedContext(
        events=[_fact_event("很长的往事" * 100) for _ in range(5)],
        exemplars=[StyleExemplar(persona_id="p1", text="例句" * 100)],
    )
    recent = [_msg("user", "长" * 500) for _ in range(6)]
    for mode in (Tier.FACT, Tier.INFERRED, Tier.BLANK):
        msgs = build_messages(_persona(), _traits(), ctx, "摘要" * 500, recent, "hi", None, mode)
        assert msgs[0]["content"] == SYSTEM_PREFIX
        assert "严禁捏造" in msgs[0]["content"]
        assert "【本轮特别指令】" in msgs[-2]["content"]
        assert msgs[-1]["content"] == "hi"


def test_used_ids_match_what_is_actually_rendered():
    """审查报告：5 条各 190 字的已确认事件，used 记录 5 条但 prompt 只放得下 4 条。"""
    evs = [_fact_event(f"{i}" + "字" * 189) for i in range(5)]
    ctx = RetrievedContext(events=evs)
    msgs = build_messages(_persona(), [], ctx, None, [], "q", None, Tier.FACT)
    block = msgs[-3]["content"]
    rendered = [e.id for e in evs if e.summary in block]
    used = P.used_ids(ctx, Tier.FACT)["events"]
    assert len(rendered) < 5
    assert used == rendered


def test_used_ids_empty_for_blank_and_excludes_inferred_in_fact_mode():
    fact = _fact_event("确认的往事")
    inferred = LifeEvent(persona_id="p1", summary="推断的往事", source_type="llm_inferred")
    ctx = RetrievedContext(events=[fact, inferred])
    assert P.used_ids(ctx, Tier.BLANK)["events"] == []
    assert P.used_ids(ctx, Tier.FACT)["events"] == [fact.id]
    assert P.used_ids(ctx, Tier.INFERRED)["events"] == [fact.id, inferred.id]


def test_wrong_fact_flagged_reply_not_fed_back_as_recent():
    flagged = _msg("assistant", "我二十岁在哈尔滨当工人")
    flagged.events = {"reply_mode": "blank", "wrong_fact": True}
    recent = [_msg("user", "你二十岁那年在哪？"), flagged]
    msgs = build_messages(
        _persona(), [], RetrievedContext(), None, recent, "再说说", None, Tier.FACT
    )
    assert "哈尔滨" not in _joined(msgs)
    assert "你二十岁那年在哪？" in _joined(msgs)
    # 仅 feedback.kind 也算
    other = _msg("assistant", "另一句错话")
    other.events = {"feedback": {"kind": "wrong_fact"}}
    msgs = build_messages(_persona(), [], RetrievedContext(), None, [other], "x", None, Tier.FACT)
    assert "另一句错话" not in _joined(msgs)
    # not_like_him 的反馈不影响
    ok = _msg("assistant", "正常回复")
    ok.events = {"feedback": {"kind": "not_like_him"}}
    msgs = build_messages(_persona(), [], RetrievedContext(), None, [ok], "x", None, Tier.FACT)
    assert "正常回复" in _joined(msgs)


def test_fact_mode_says_forget_details_not_in_fact_area():
    ctx = RetrievedContext(events=[_fact_event("在苏州织过丝绸")])
    msgs = build_messages(_persona(), [], ctx, None, [], "q", None, Tier.FACT)
    assert "不在事实区，就说不记得" in msgs[-2]["content"]


def test_weak_guard_when_no_fact_event_but_chitchat_stays_fact_mode():
    """没有任何事实档 L2 命中时追加弱约束；闲聊仍是 FACT 模式，不被当成 BLANK。"""
    msgs = build_messages(
        _persona(), [], RetrievedContext(), None, [], "今天天气真好", None, Tier.FACT
    )
    tail = msgs[-2]["content"]
    assert "不要提供该人物的具体个人经历细节" in tail
    assert "记不清" not in tail  # 不是 BLANK 指令
    # 有事实档 L2 命中时不追加
    ctx = RetrievedContext(events=[_fact_event("在苏州织过丝绸")])
    msgs = build_messages(_persona(), [], ctx, None, [], "聊聊苏州", None, Tier.FACT)
    assert "不要提供该人物的具体个人经历细节" not in msgs[-2]["content"]
    # 只有推断命中也追加
    inferred = RetrievedContext(
        events=[LifeEvent(persona_id="p1", summary="可能去过北京", source_type="llm_inferred")]
    )
    msgs = build_messages(_persona(), [], inferred, None, [], "q", None, Tier.INFERRED)
    assert "不要提供该人物的具体个人经历细节" in msgs[-2]["content"]


def test_rejected_event_not_rendered_even_if_passed_in():
    ev = _fact_event("被否定的往事", rejected=True)
    for mode in (Tier.FACT, Tier.INFERRED):
        msgs = build_messages(
            _persona(), [], RetrievedContext(events=[ev]), None, [], "q", None, mode
        )
        assert "被否定的往事" not in _joined(msgs)
