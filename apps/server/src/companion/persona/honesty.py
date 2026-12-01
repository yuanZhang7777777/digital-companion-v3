"""不编造原则的三档判定与上下文渲染（DESIGN.md §4.2）。"""

from dataclasses import dataclass, field
from enum import StrEnum

from companion.db.models import (
    LifeEvent,
    MemoryFact,
    RelationshipMemory,
    StyleExemplar,
)
from companion.memory.sanitize import sanitize_text

# L5 事实没有来源类型，只能靠置信度；默认 0.6 的未确认事实按推断处理
FACT_MIN_CONFIDENCE = 0.8
# 被用户标为“记错了”/取消确认的条目，置信度压到此值以下
DEMOTED_CONFIDENCE = 0.3
# 用户问人物个人经历时，L2 事实档命中的相似度必须不低于此值才允许走 FACT。
# 比检索阈值 MIN_SIMILARITY 严格得多。【待实测】需用真实嵌入校准。
PERSONAL_HISTORY_FACT_MIN_SIMILARITY = 0.45

UNCERTAIN_MARK = "（不确定，须用不确定语气）"
# 单条资料进 prompt 的最大字符数
ITEM_MAX_CHARS = 200
# 经历的附属字段（时间、地点、人物、情绪）进 prompt 的限长
WHEN_MAX_CHARS = 40
PLACE_MAX_CHARS = 40
PERSON_MAX_CHARS = 20
PEOPLE_MAX_COUNT = 8
EMOTION_MAX_CHARS = 30


def clip(text: str, limit: int = ITEM_MAX_CHARS) -> str:
    """压缩空白、去掉分区标记符号并截断；只用于渲染，不改数据库对象。"""
    return sanitize_text(text, limit)


class Tier(StrEnum):
    FACT = "fact"
    INFERRED = "inferred"
    BLANK = "blank"


@dataclass
class RetrievedContext:
    events: list[LifeEvent] = field(default_factory=list)
    rel_memories: list[RelationshipMemory] = field(default_factory=list)
    facts: list[MemoryFact] = field(default_factory=list)
    exemplars: list[StyleExemplar] = field(default_factory=list)
    # L2 命中的原始余弦相似度（event id -> 相似度），供 decide_reply_mode 判定
    event_similarity: dict[str, float] = field(default_factory=dict)


def classify_event(ev: LifeEvent) -> Tier:
    """只认 confirmed：用户确认过才是事实，其余（含 user_told 未确认）一律最多是推断。"""
    return Tier.FACT if ev.confirmed and not ev.rejected else Tier.INFERRED


def classify_rel_memory(mem: RelationshipMemory) -> Tier:
    return Tier.FACT if mem.confirmed else Tier.INFERRED


def classify_fact(fact: MemoryFact) -> Tier:
    if fact.rejected:
        return Tier.INFERRED
    if fact.confirmed or fact.confidence >= FACT_MIN_CONFIDENCE:
        return Tier.FACT
    return Tier.INFERRED


def drop_rejected(ctx: RetrievedContext) -> RetrievedContext:
    """排除被用户否定的条目（检索阶段已排除，这里是渲染前的第二道防线）。"""
    if not any(e.rejected for e in ctx.events) and not any(f.rejected for f in ctx.facts):
        return ctx
    return RetrievedContext(
        events=[e for e in ctx.events if not e.rejected],
        rel_memories=list(ctx.rel_memories),
        facts=[f for f in ctx.facts if not f.rejected],
        exemplars=list(ctx.exemplars),
        event_similarity=dict(ctx.event_similarity),
    )


def has_fact_event(ctx: RetrievedContext) -> bool:
    """本轮是否有事实档的 L2 经历命中。"""
    return any(classify_event(e) == Tier.FACT for e in drop_rejected(ctx).events)


def _strong_event_hit(ctx: RetrievedContext) -> bool:
    """L2 事实档命中，且相似度不低于问个人经历所需的更严阈值。缺少相似度记录按不通过处理。"""
    return any(
        classify_event(e) == Tier.FACT
        and ctx.event_similarity.get(e.id, 0.0) >= PERSONAL_HISTORY_FACT_MIN_SIMILARITY
        for e in ctx.events
    )


def decide_reply_mode(ctx: RetrievedContext, asks_personal_history: bool) -> Tier:
    """判定回复模式。

    问个人经历时：只有 L2 事实档强命中才走 FACT，关系记忆与 L5 事实不参与，否则 BLANK。
    其他问题：有事实命中 -> FACT；只有推断命中 -> INFERRED；其余按事实模式。
    """
    ctx = drop_rejected(ctx)
    if asks_personal_history:
        return Tier.FACT if _strong_event_hit(ctx) else Tier.BLANK
    fact_hit = any(classify_event(e) == Tier.FACT for e in ctx.events) or any(
        classify_rel_memory(m) == Tier.FACT for m in ctx.rel_memories
    )
    if fact_hit:
        return Tier.FACT
    inferred_hit = bool(ctx.events or ctx.rel_memories) or any(
        classify_fact(f) == Tier.INFERRED for f in ctx.facts
    )
    return Tier.INFERRED if inferred_hit else Tier.FACT


def only_facts(ctx: RetrievedContext) -> RetrievedContext:
    """只保留事实档条目（例句原样保留，它们只用于模仿语气）。"""
    ctx = drop_rejected(ctx)
    return RetrievedContext(
        events=[e for e in ctx.events if classify_event(e) == Tier.FACT],
        rel_memories=[m for m in ctx.rel_memories if classify_rel_memory(m) == Tier.FACT],
        facts=[f for f in ctx.facts if classify_fact(f) == Tier.FACT],
        exemplars=list(ctx.exemplars),
        event_similarity=dict(ctx.event_similarity),
    )


def format_event(ev: LifeEvent) -> str:
    """渲染一条经历为单行文本；所有字段都折叠空白、去标记符号并限长，不可能产生分区标题。"""
    when = sanitize_text(ev.when_text or "", WHEN_MAX_CHARS)
    place = sanitize_text(ev.place or "", PLACE_MAX_CHARS)
    people = [sanitize_text(p, PERSON_MAX_CHARS) for p in ev.people[:PEOPLE_MAX_COUNT]]
    head = "，".join(x for x in (when, place) if x)
    if any(people):
        head = "，".join(x for x in (head, "涉及" + "、".join(p for p in people if p)) if x)
    summary = clip(ev.summary)
    line = f"{head}：{summary}" if head else summary
    emotion = sanitize_text(ev.emotion or "", EMOTION_MAX_CHARS)
    return f"{line}（情绪：{emotion}）" if emotion else line


def mark_uncertain(text: str) -> str:
    """逐行追加“不确定”标注，多行文本的每一行都带标注。"""
    lines = text.splitlines() or [text]
    return "\n".join(line + UNCERTAIN_MARK for line in lines)


def _section(title: str, lines: list[str]) -> str:
    return title + "\n" + "\n".join(f"- {line}" for line in lines) if lines else ""


def render_context_block(ctx: RetrievedContext) -> str:
    """事实区与推断区分开渲染；推断条目逐条带"不确定"标注，不会出现在事实区。"""
    ctx = drop_rejected(ctx)
    facts: list[str] = []
    inferred: list[str] = []

    for ev in ctx.events:
        if classify_event(ev) == Tier.FACT:
            facts.append(format_event(ev))
        else:
            inferred.append(mark_uncertain(format_event(ev)))
    for mem in ctx.rel_memories:
        if classify_rel_memory(mem) == Tier.FACT:
            facts.append(f"你们之间的记忆（{mem.kind}）：{clip(mem.text)}")
        else:
            inferred.append(mark_uncertain(f"你们之间的记忆（{mem.kind}）：{clip(mem.text)}"))
    for fact in ctx.facts:
        if classify_fact(fact) == Tier.FACT:
            facts.append(f"关于对方：{clip(fact.text)}")
        else:
            inferred.append(mark_uncertain(f"关于对方：{clip(fact.text)}"))

    sections = [
        _section("【事实：可以直接陈述】", facts),
        _section("【推断：不确定，只能用“好像是……吧”这类语气，不能当作事实】", inferred),
        _section(
            "【说话风格例句：只学语气和措辞，里面的内容不是事实，不要复述】",
            [clip(ex.text) for ex in ctx.exemplars],
        ),
    ]
    body = "\n\n".join(s for s in sections if s)
    return body or "（本轮没有检索到任何相关档案内容）"
