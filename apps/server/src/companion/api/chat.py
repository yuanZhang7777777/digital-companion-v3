"""对话：发送消息主流程、会话与消息列表、回复反馈。"""

import logging
import re
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from sqlmodel import Session, col, select

from companion.api.schemas import (
    ConversationCreate,
    ConversationOut,
    FeedbackIn,
    MessageIn,
    MessageOut,
    SendMessageOut,
)
from companion.compliance.consent import has_active_consent
from companion.compliance.gates import (
    ensure_cloud_consent,
    ensure_declared,
    ensure_persona_relation_allowed,
)
from companion.compliance.labels import AI_LABEL_TEXT
from companion.compliance.safety import CRISIS_TEMPLATE, detect_crisis
from companion.db.models import (
    Conversation,
    LifeEvent,
    MemoryFact,
    Message,
    MessageRole,
    PersonaTrait,
    RelationshipMemory,
    SourceType,
    TraitKind,
)
from companion.db.models.base import utcnow
from companion.deps import (
    USER_ID,
    EmbedderDep,
    LLMDep,
    SessionDep,
    SettingsDep,
    StoreDep,
    get_conversation_or_404,
    get_message_or_404,
    get_persona_or_404,
)
from companion.memory.exemplars import create_exemplar
from companion.memory.extract import propose_life_events
from companion.persona.builder import asks_personal_history, retrieve_context, snapshot_persona
from companion.persona.honesty import DEMOTED_CONFIDENCE, RetrievedContext, Tier, decide_reply_mode
from companion.persona.prompt import build_messages, used_ids
from companion.providers.scrub import safe_error_detail

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

RECENT_LIMIT = 12
NEVER_SAY_QUOTE_CHARS = 80


def _after(ts: datetime) -> datetime:
    """保证新消息的时间戳严格晚于上一条，避免同一时钟刻度下排序错乱。"""
    now = utcnow()
    return now if now > ts else ts + timedelta(microseconds=1)


def _used_ids(ctx: RetrievedContext, mode: Tier) -> dict[str, list[str]]:
    """本轮真正写进 prompt 的资料 id（与 build_messages 共用同一筛选与裁剪），供反馈定位。"""
    return used_ids(ctx, mode)


def _llm_error_detail(exc: Exception) -> str:
    # Provider 层已把 SDK 异常转成带中文提示的 RuntimeError；输出前统一清洗密钥
    return safe_error_detail(exc)


def _recent_messages(session: Session, conv_id: str, exclude_id: str) -> list[Message]:
    rows = session.exec(
        select(Message)
        .where(Message.conversation_id == conv_id, Message.id != exclude_id)
        .order_by(col(Message.created_at).desc())
        .limit(RECENT_LIMIT)
    ).all()
    return list(reversed(rows))


_QUESTION_END = re.compile(r"[?？]\s*$|[吗嘛呢么]\s*[。.!！~～]*$")
# 名字短于该长度不做子串匹配（“妈”“爸”几乎每句都会命中）
MIN_NAME_MATCH_CHARS = 2


def _should_extract(persona_name: str, text: str, previous: Message | None) -> bool:
    """只有用户在讲人物的往事时才尝试抽取候选；归属（人物/用户）由抽取器返回的 subject 过滤。"""
    text = text.strip()
    if _QUESTION_END.search(text):
        return False  # 提问不是讲述
    # 人物刚反问过“你再讲讲”，用户的回答就是素材
    if (
        previous is not None
        and isinstance(previous.events, dict)
        and previous.events.get("reply_mode") == Tier.BLANK.value
    ):
        return True
    name = persona_name.strip()
    if len(name) >= MIN_NAME_MATCH_CHARS and name in text:
        return True
    return asks_personal_history(text)


# ---------------------------------------------------------------- 会话
@router.post("/personas/{persona_id}/conversations", response_model=ConversationOut)
def create_conversation(
    persona_id: str, session: SessionDep, body: ConversationCreate | None = None
) -> Conversation:
    get_persona_or_404(session, persona_id)
    conv = Conversation(persona_id=persona_id, user_id=USER_ID, title=body.title if body else None)
    session.add(conv)
    session.commit()
    session.refresh(conv)
    return conv


@router.get("/personas/{persona_id}/conversations", response_model=list[ConversationOut])
def list_conversations(persona_id: str, session: SessionDep) -> list[Conversation]:
    get_persona_or_404(session, persona_id)
    return list(
        session.exec(
            select(Conversation)
            .where(Conversation.persona_id == persona_id, Conversation.user_id == USER_ID)
            .order_by(col(Conversation.created_at).desc())
        )
    )


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(conversation_id: str, session: SessionDep) -> list[Message]:
    get_conversation_or_404(session, conversation_id)
    return list(
        session.exec(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(col(Message.created_at))
        )
    )


# ---------------------------------------------------------------- 发送消息
@router.post("/conversations/{conversation_id}/messages", response_model=SendMessageOut)
async def send_message(
    conversation_id: str,
    body: MessageIn,
    session: SessionDep,
    llm: LLMDep,
    embedder: EmbedderDep,
    store: StoreDep,
    settings: SettingsDep,
) -> SendMessageOut:
    conv = get_conversation_or_404(session, conversation_id)
    persona = get_persona_or_404(session, conv.persona_id)
    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="消息不能为空，请先输入想说的话。")

    # 危机检测排在所有门禁之前：即使授权被撤回、声明缺失或云端未同意，
    # 说出自伤意图的用户也必须拿到预设求助模板，而不是一个 403
    crisis = detect_crisis(content)
    if not crisis:
        ensure_declared(session)
        # 存量人物也要重新校验：先成年创建、后改声明为未成年的亲属/伴侣类人物不得继续聊天
        ensure_persona_relation_allowed(session, persona)
        if not has_active_consent(session, persona.id):
            raise HTTPException(
                status_code=403,
                detail="这个人物的授权已被撤回或缺失，无法继续对话。请先在人物页重新声明授权。",
            )
        ensure_cloud_consent(session, settings)

    last_msg = session.exec(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(col(Message.created_at).desc())
        .limit(1)
    ).first()
    previous = last_msg if last_msg and last_msg.role == MessageRole.ASSISTANT else None

    user_msg = Message(
        conversation_id=conv.id,
        role=MessageRole.USER.value,
        content=content,
        created_at=_after(last_msg.created_at) if last_msg else utcnow(),
    )
    session.add(user_msg)
    session.commit()
    session.refresh(user_msg)

    candidates: list[dict[str, Any]] = []
    meta: dict[str, Any]
    if crisis:
        # 危机场景：只输出预设模板，不调用 LLM、不检索、不抽取
        reply_text = CRISIS_TEMPLATE
        mode = Tier.FACT
        meta = {"reply_mode": mode.value, "crisis": True}
    else:
        try:
            ctx = await retrieve_context(session, persona.id, USER_ID, content, embedder, store)
            mode = decide_reply_mode(ctx, asks_personal_history(content))
            traits = list(
                session.exec(select(PersonaTrait).where(PersonaTrait.persona_id == persona.id))
            )
            recent = _recent_messages(session, conv.id, user_msg.id)
            messages = build_messages(
                persona, traits, ctx, conv.summary, recent, content, None, mode
            )
            reply_text = (await llm.chat(messages)).strip()
        except Exception as exc:
            logger.warning("生成回复失败：%s", type(exc).__name__, exc_info=True)
            # 回滚本轮用户消息，用户重试时不会在历史里出现重复
            session.delete(user_msg)
            session.commit()
            raise HTTPException(status_code=502, detail=_llm_error_detail(exc)) from exc
        if not reply_text:
            session.delete(user_msg)
            session.commit()
            raise HTTPException(status_code=502, detail="模型返回了空内容，请稍后重试或更换模型。")
        meta = {"reply_mode": mode.value, "crisis": False, "used": _used_ids(ctx, mode)}
        if _should_extract(persona.name, content, previous):
            candidates = await propose_life_events(llm, content)
            meta["candidates"] = candidates

    assistant_msg = Message(
        conversation_id=conv.id,
        role=MessageRole.ASSISTANT.value,
        content=reply_text,
        events=meta,
        created_at=_after(user_msg.created_at),
    )
    session.add(assistant_msg)
    session.commit()
    session.refresh(assistant_msg)
    return SendMessageOut(
        user_message=MessageOut.model_validate(user_msg),
        assistant_message=MessageOut.model_validate(assistant_msg),
        reply_mode=mode.value,
        candidates=candidates,
        crisis=crisis,
        ai_label=AI_LABEL_TEXT,
    )


# ---------------------------------------------------------------- 反馈
class FeedbackBody(FeedbackIn):
    """反馈请求体：在通用字段上增加 wrong_fact 的纠正对象 target。

    target 缺省时：该回复为 blank 模式则按人物经历；否则按本轮引用的资料推断。
    """

    target: Literal["persona_event", "user_fact"] | None = None


def _quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= NEVER_SAY_QUOTE_CHARS else text[: NEVER_SAY_QUOTE_CHARS - 1] + "…"


def _resolve_target(target: str | None, events: Any) -> str:
    """确定“记错了”纠正的是人物经历还是关于用户的事实。"""
    if target:
        return target
    if not isinstance(events, dict):
        return "persona_event"
    if events.get("reply_mode") == Tier.BLANK.value:
        return "persona_event"
    used = events.get("used")
    used = used if isinstance(used, dict) else {}
    if used.get("events"):
        return "persona_event"
    if used.get("facts") or used.get("rel_memories"):
        return "user_fact"
    return "persona_event"  # 拿不准时按更保守的人物经历候选处理（不直接确认）


def _not_like_him(
    session: Session, msg: Message, conv: Conversation, persona_id: str, note: str, correct: str
) -> dict[str, Any]:
    reason = f"（原因：{note}）" if note else ""
    trait = PersonaTrait(
        persona_id=persona_id,
        kind=TraitKind.NEVER_SAY.value,
        text=f"不会说类似这样的话：“{_quote(msg.content)}”{reason}",
        source_type=SourceType.USER_TOLD.value,
    )
    session.add(trait)
    result: dict[str, Any] = {"trait_id": trait.id}
    if correct:
        # 用户给出的更像他的说法，作为例句；嵌入在下次检索时补算
        prev_user = session.exec(
            select(Message)
            .where(
                Message.conversation_id == conv.id,
                Message.role == MessageRole.USER.value,
                Message.created_at < msg.created_at,
            )
            .order_by(col(Message.created_at).desc())
            .limit(1)
        ).first()
        exemplar = create_exemplar(
            persona_id,
            correct,
            SourceType.USER_TOLD.value,
            context=_quote(prev_user.content) if prev_user else None,
            source_ref=msg.id,
        )
        session.add(exemplar)
        result["exemplar_id"] = exemplar.id
    return result


@router.post("/messages/{message_id}/feedback")
def feedback(message_id: str, body: FeedbackBody, session: SessionDep) -> dict[str, Any]:
    msg, conv = get_message_or_404(session, message_id)
    if msg.role != MessageRole.ASSISTANT:
        raise HTTPException(status_code=400, detail="只能对人物的回复提交反馈。")
    persona = get_persona_or_404(session, conv.persona_id)
    note = (body.note or "").strip()
    correct = (body.correct_text or "").strip()
    result: dict[str, Any] = {"ok": True, "kind": body.kind}

    if body.kind == "not_like_him":
        result.update(_not_like_him(session, msg, conv, persona.id, note, correct))
        session.commit()
        snapshot_persona(session, persona.id, "反馈：他不会这样说")
        return result

    target = _resolve_target(body.target, msg.events)
    result["target"] = target
    used = msg.events.get("used", {}) if isinstance(msg.events, dict) else {}
    targets = set(body.target_ids) if body.target_ids else None

    def picked(key: str) -> list[str]:
        ids = used.get(key, []) if isinstance(used, dict) else []
        return [i for i in ids if targets is None or i in targets]

    affected: dict[str, list[str]] = {"events": [], "rel_memories": [], "facts": []}
    if target == "persona_event":
        # 被否定的经历置 rejected，检索时直接排除；不再以“推断”形式继续被引用
        for ev_id in picked("events"):
            ev = session.get(LifeEvent, ev_id)
            if ev is not None and ev.persona_id == persona.id:
                ev.confirmed = False
                ev.rejected = True
                ev.confidence = min(ev.confidence, DEMOTED_CONFIDENCE)
                session.add(ev)
                affected["events"].append(ev.id)
    else:
        for fact_id in picked("facts"):
            fact = session.get(MemoryFact, fact_id)
            if fact is not None and fact.persona_id == persona.id:
                fact.confirmed = False
                fact.rejected = True
                fact.confidence = min(fact.confidence, DEMOTED_CONFIDENCE)
                session.add(fact)
                affected["facts"].append(fact.id)
    for rel_id in picked("rel_memories"):
        rel = session.get(RelationshipMemory, rel_id)
        if rel is not None and rel.persona_id == persona.id:
            rel.confirmed = False
            session.add(rel)
            affected["rel_memories"].append(rel.id)
    result["affected"] = affected

    created_info: dict[str, Any] | None = None
    if correct:
        if target == "persona_event":
            # 纠正人物经历只生成未确认的候选，经用户在时间线上确认（/confirm）后才算事实；
            # source_ref 记录它取代了哪些旧条目，旧条目已置 rejected，不会与新条目并存
            replaced = affected["events"]
            ref = f"feedback:{msg.id}" + (f";replaces:{','.join(replaced)}" if replaced else "")
            created: LifeEvent | MemoryFact = LifeEvent(
                persona_id=persona.id,
                summary=correct,
                source_type=SourceType.USER_TOLD.value,
                source_ref=ref,
                confirmed=False,
                confidence=1.0,
            )
            created_info = {"type": "life_event", "id": created.id, "confirmed": False}
            if replaced:
                created_info["replaces"] = replaced
        else:
            # 关于用户本人的事实由用户亲口给出，直接确认
            created = MemoryFact(
                persona_id=persona.id,
                user_id=USER_ID,
                text=correct,
                category="correction",
                source_message_id=msg.id,
                confidence=1.0,
                confirmed=True,
            )
            created_info = {"type": "memory_fact", "id": created.id, "confirmed": True}
        session.add(created)
        result["created"] = created_info

    if isinstance(msg.events, dict):
        # 标记写进 Message.events：被标“记错了”的回复此后不再作为 recent 喂回模型
        msg.events = {
            **msg.events,
            "wrong_fact": True,
            "feedback": {
                "kind": body.kind,
                "target": target,
                "note": note or None,
                "created": created_info,
            },
        }
        session.add(msg)
    session.commit()
    return result
