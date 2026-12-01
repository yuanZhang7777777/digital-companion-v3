"""检索上下文、人设快照与回滚。只依赖 VectorStore / EmbeddingProvider 协议。"""

import base64
import re
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlmodel import Session, col, select

from companion.db.models import (
    LifeEvent,
    MemoryFact,
    Persona,
    PersonaTrait,
    PersonaVersion,
    RelationshipMemory,
    SourceType,
    StyleExemplar,
    StyleProfile,
)
from companion.memory.retrieve import (
    MAX_EVENTS,
    MAX_EXEMPLARS,
    MAX_FACTS,
    MAX_REL_MEMORIES,
    OVERSAMPLE,
    as_utc,
    importance_weight,
    rerank,
    time_decay_weight,
)
from companion.persona.honesty import RetrievedContext
from companion.providers.base import EmbeddingProvider
from companion.vectorstore.base import VectorStore

# 快照里记录的 Persona 字段（不含 id/version/status/时间戳）
_PERSONA_FIELDS = (
    "name",
    "relation_to_user",
    "call_user_as",
    "birth_year",
    "hometown",
    "occupation",
    "dialect",
    "avatar_path",
    "voice_id",
)
_EMBED_BATCH = 64


class PersonaNotFoundError(LookupError):
    pass


class VersionNotFoundError(LookupError):
    pass


# ---------------------------------------------------------------- 个人经历提问识别

# 常见繁体字 -> 简体，只覆盖提问里高频出现的字；全角字符另由 NFKC 处理
_TRAD = str.maketrans(
    {
        "學": "学",
        "歲": "岁",
        "嗎": "吗",
        "麼": "么",
        "時": "时",
        "讀": "读",
        "兒": "儿",
        "親": "亲",
        "媽": "妈",
        "爺": "爷",
        "當": "当",
        "還": "还",
        "這": "这",
        "個": "个",
        "說": "说",
        "講": "讲",
        "誰": "谁",
        "鄉": "乡",
        "裡": "里",
        "裏": "里",
        "邊": "边",
        "戰": "战",
        "們": "们",
        "經": "经",
        "歷": "历",
        "幾": "几",
        "憶": "忆",
        "結": "结",
        "業": "业",
        "軍": "军",
        "黨": "党",
        "愛": "爱",
        "戀": "恋",
        "過": "过",
        "後": "后",
        "長": "长",
        "開": "开",
        "間": "间",
        "關": "关",
        "係": "系",
        "認": "认",
        "識": "识",
        "養": "养",
        "難": "难",
        "為": "为",
        "爲": "为",
        "會": "会",
        "國": "国",
        "買": "买",
        "窮": "穷",
        "錢": "钱",
        "隊": "队",
        "從": "从",
        "對": "对",
        "記": "记",
        "麽": "么",
        "點": "点",
        "樣": "样",
        "別": "别",
        "歡": "欢",
        "興": "兴",
        "飯": "饭",
        "農": "农",
        "區": "区",
        "廠": "厂",
        "場": "场",
        "園": "园",
        "實": "实",
        "習": "习",
        "無": "无",
        "運": "运",
        "動": "动",
        "傷": "伤",
        "夢": "梦",
        "婦": "妇",
        "孫": "孙",
        "號": "号",
        "師": "师",
        "傳": "传",
        "來": "来",
        "將": "将",
        "與": "与",
        "沒": "没",
        "訴": "诉",
        "請": "请",
        "問": "问",
        "話": "话",
        "課": "课",
        "覺": "觉",
        "約": "约",
        "紀": "纪",
        "體": "体",
        "歸": "归",
        "圖": "图",
        "專": "专",
        "門": "门",
        "東": "东",
        "遠": "远",
    }
)

# “你知道/还记得……”这类心理动词框架：你在这里是话头，不是被问往事的主语
_MENTAL_FRAME = re.compile(
    r"[你您妳](?:还|也|都|不|就)?(?:知不知道|知道|记不记得|记得|晓得|猜到?|觉得|以为|看到?|听说|"
    r"懂|明白|相信|想象|想想|想到)"
)
_YOU = re.compile(r"[你您妳]")
# 单数的“我”（排除“我们”）：说话的是用户自己
_ME = re.compile(r"我(?!们)")

# 往事/经历/履历类线索词
_HISTORY_WORDS = (
    "那年",
    "小时候",
    "小时",
    "年轻时",
    "年轻的时候",
    "年少",
    "当年",
    "那会儿",
    "那会",
    "那时",
    "当时",
    "那阵",
    "那段时间",
    "以前",
    "从前",
    "过去",
    "童年",
    "经历",
    "老家",
    "祖籍",
    "籍贯",
    "出生",
    "生于",
    "生在",
    "在哪",
    "住哪",
    "住在",
    "住过",
    "去过",
    "读书",
    "上学",
    "上大学",
    "读大学",
    "大学",
    "中学",
    "初中",
    "高中",
    "小学",
    "毕业",
    "宿舍",
    "工作过",
    "第一份",
    "第一次",
    "第一个",
    "工作",
    "职业",
    "做什么的",
    "干什么的",
    "结婚",
    "成家",
    "初恋",
    "恋爱",
    "相亲",
    "对象",
    "参军",
    "当兵",
    "入伍",
    "打仗",
    "战争",
    "入党",
    "下乡",
    "插队",
    "知青",
    "退休",
    "最难忘",
    "难忘",
    "遗憾",
    "后悔",
    "哪里人",
    "哪儿人",
    "哪人",
    "哪的人",
    "哪年",
    "属什么",
    "属相",
    "多大",
    "几岁",
    "多少岁",
    "年纪",
    "年龄",
    "兄弟",
    "姐妹",
    "兄妹",
    "姐弟",
    "爸妈",
    "父母",
    "爹娘",
    "爸爸",
    "妈妈",
    "爷爷",
    "奶奶",
    "外公",
    "外婆",
    "家里",
    "家境",
    "家人",
    "老伴",
    "老公",
    "老婆",
    "丈夫",
    "妻子",
    "孩子",
    "儿女",
    "子女",
    "怎么认识",
    "怎么遇",
    "怎么相识",
    "怎么结识",
    "怎么在一起",
    "怎么相遇",
)
_EXPERIENCE_PATTERN = re.compile(r"(?:当|做|干|待|参加|上|读|念|学|去|住|来|开|教|演|入|拿|得)过")
_AGE_PATTERN = re.compile(r"[0-9一二三四五六七八九十两]+岁")
_YEAR_PATTERN = re.compile(r"(?:19|20)\d{2}年|[0-9一二三四五六七八九〇零]{2,4}年代")
# 疑问/请求线索：没有“你”的句子必须有它，才算在向人物提问
_INTERROGATIVE = re.compile(
    r"[?？]|吗|么$|呢|吧$|哪|谁|什么|怎么|怎样|如何|几|多少|多大|为什么|为啥|"
    r"是不是|有没有|(.)不\1|讲讲|说说|聊聊|讲一讲|说一说|告诉我|想知道|给我讲"
)
_RECALL_WORDS = ("还记得", "记不记得", "想得起", "记得吗", "记得不")


def _normalize_question(text: str) -> str:
    """NFKC 归一化（全角转半角）、繁转简、去空白与零宽字符。"""
    text = unicodedata.normalize("NFKC", text).translate(_TRAD)
    text = re.sub(r"[\s\u200b-\u200f\u2060\ufeff]+", "", text)
    return text.lower()


def asks_personal_history(text: str) -> bool:
    """判断用户是否在问人物本人的往事/履历。

    判定：有往事线索，且不是“只在说用户自己”，并且（明确问“你”，或带有疑问/请求语气）。
    “你知道我小时候在哪吗”问的是用户自己的往事，返回 False。
    这只是快速通道：漏判时还有 prompt 里的保守兜底约束。
    """
    compact = _normalize_question(text)
    if not compact:
        return False
    has_cue = (
        any(w in compact for w in _HISTORY_WORDS)
        or _EXPERIENCE_PATTERN.search(compact) is not None
        or _AGE_PATTERN.search(compact) is not None
        or _YEAR_PATTERN.search(compact) is not None
    )
    if not has_cue:
        return False
    # 去掉“你知道/还记得”这类话头后，剩下的句子里还有没有对人物说的“你”
    remainder = _MENTAL_FRAME.sub("", compact)
    addressed = _YOU.search(remainder) is not None
    if _ME.search(remainder) and not addressed:
        return False  # 只在说用户自己的事
    if addressed:
        return True
    return _INTERROGATIVE.search(compact) is not None or any(w in compact for w in _RECALL_WORDS)


# ---------------------------------------------------------------- 检索


def _encode(vec: list[float]) -> bytes:
    """float32 小端字节，与 vectorstore 的 encode_vec 格式一致。"""
    return np.asarray(vec, dtype="<f4").tobytes()


def _event_text(ev: LifeEvent) -> str:
    parts = [ev.when_text, ev.place, "、".join(ev.people), ev.summary]
    return " ".join(p for p in parts if p)


async def embed_missing(session: Session, persona_id: str, embedder: EmbeddingProvider) -> int:
    """给该人物下缺少嵌入的记录补算嵌入，返回补算条数。"""
    groups: list[tuple[type, Callable[[Any], str]]] = [
        (LifeEvent, _event_text),
        (RelationshipMemory, lambda r: r.text),
        (MemoryFact, lambda r: r.text),
        (StyleExemplar, lambda r: r.text),
    ]
    done = 0
    for model, text_of in groups:
        rows = session.exec(
            select(model).where(model.persona_id == persona_id, col(model.embedding).is_(None))
        ).all()
        for i in range(0, len(rows), _EMBED_BATCH):
            batch = rows[i : i + _EMBED_BATCH]
            vectors = await embedder.embed([text_of(r) for r in batch])
            for row, vec in zip(batch, vectors, strict=True):
                row.embedding = _encode(vec)
                session.add(row)
            done += len(batch)
    if done:
        session.commit()
    return done


def _rank(
    rows: list[Any],
    qvec: list[float],
    store: VectorStore,
    limit: int,
    weight_of: Callable[[Any], float],
    similarities: dict[str, float] | None = None,
) -> list[Any]:
    """向量检索 + 加权重排。维度与查询不一致的旧嵌入直接忽略。

    similarities 不为 None 时，把命中条目的原始余弦相似度写进去。
    """
    want = len(qvec) * 4
    candidates = [(r.id, r.embedding) for r in rows if r.embedding and len(r.embedding) == want]
    if not candidates:
        return []
    hits = store.search(qvec, candidates, limit * OVERSAMPLE)
    by_id = {r.id: r for r in rows}
    weights = {r.id: weight_of(r) for r in rows}
    if similarities is not None:
        similarities.update(dict(hits))
    return [by_id[i] for i in rerank(hits, weights, limit)]


async def retrieve_context(
    session: Session,
    persona_id: str,
    user_id: str,
    query_text: str,
    embedder: EmbeddingProvider,
    store: VectorStore,
) -> RetrievedContext:
    """检索 L2/L4/L5/例句。L2 与例句按 persona_id；L4/L5 另按 user_id 过滤，防串档。"""
    query = query_text.strip()
    if not query:
        return RetrievedContext()
    await embed_missing(session, persona_id, embedder)
    [qvec] = await embedder.embed([query])
    now = datetime.now(UTC)

    # 被用户否定（rejected）的经历与事实在检索阶段直接排除
    events = list(
        session.exec(
            select(LifeEvent).where(
                LifeEvent.persona_id == persona_id, col(LifeEvent.rejected).is_(False)
            )
        )
    )
    rels = list(
        session.exec(
            select(RelationshipMemory).where(
                RelationshipMemory.persona_id == persona_id,
                RelationshipMemory.user_id == user_id,
            )
        )
    )
    facts = [
        f
        for f in session.exec(
            select(MemoryFact).where(
                MemoryFact.persona_id == persona_id,
                MemoryFact.user_id == user_id,
                col(MemoryFact.rejected).is_(False),
            )
        )
        if f.valid_to is None or as_utc(f.valid_to) >= now
    ]
    # 例句只取已确认的：未确认的（抽取/导入/推断来源）不进 prompt
    exemplars = list(
        session.exec(
            select(StyleExemplar).where(
                StyleExemplar.persona_id == persona_id, col(StyleExemplar.confirmed).is_(True)
            )
        )
    )

    event_sims: dict[str, float] = {}
    ranked_events = _rank(
        events, qvec, store, MAX_EVENTS, lambda e: importance_weight(e.importance), event_sims
    )
    return RetrievedContext(
        events=ranked_events,
        event_similarity={e.id: event_sims[e.id] for e in ranked_events},
        rel_memories=_rank(rels, qvec, store, MAX_REL_MEMORIES, lambda _: 1.0),
        facts=_rank(facts, qvec, store, MAX_FACTS, lambda f: time_decay_weight(f.created_at, now)),
        exemplars=_rank(exemplars, qvec, store, MAX_EXEMPLARS, lambda _: 1.0),
    )


# ---------------------------------------------------------------- 快照与回滚


def _get_persona(session: Session, persona_id: str) -> Persona:
    persona = session.get(Persona, persona_id)
    if persona is None:
        raise PersonaNotFoundError("找不到这个人物，可能已被删除。")
    return persona


def _b64(data: bytes | None) -> str | None:
    return base64.b64encode(data).decode("ascii") if data else None


def _unb64(data: str | None) -> bytes | None:
    return base64.b64decode(data) if data else None


def _build_snapshot(session: Session, persona: Persona) -> dict:
    """人设定义的快照：身份卡、性格条目、风格统计、例句。经历/记忆不在内。"""
    traits = session.exec(select(PersonaTrait).where(PersonaTrait.persona_id == persona.id))
    exemplars = session.exec(select(StyleExemplar).where(StyleExemplar.persona_id == persona.id))
    profile = session.get(StyleProfile, persona.id)
    return {
        "persona": {f: getattr(persona, f) for f in _PERSONA_FIELDS},
        "traits": sorted(
            (
                {
                    "id": t.id,
                    "kind": t.kind,
                    "text": t.text,
                    "source_type": t.source_type,
                    "confirmed": t.confirmed,
                }
                for t in traits
            ),
            key=lambda d: d["id"],
        ),
        "style_profile": (
            {
                "avg_sentence_len": profile.avg_sentence_len,
                "particles": profile.particles,
                "punctuation_habits": profile.punctuation_habits,
                "emoji_rate": profile.emoji_rate,
            }
            if profile
            else None
        ),
        "exemplars": sorted(
            (
                {
                    "id": x.id,
                    "context": x.context,
                    "text": x.text,
                    "source_type": x.source_type,
                    "source_ref": x.source_ref,
                    "confirmed": x.confirmed,
                    "embedding": _b64(x.embedding),
                }
                for x in exemplars
            ),
            key=lambda d: d["id"],
        ),
    }


def _latest_version(session: Session, persona_id: str) -> PersonaVersion | None:
    return session.exec(
        select(PersonaVersion)
        .where(PersonaVersion.persona_id == persona_id)
        .order_by(col(PersonaVersion.version).desc())
        .limit(1)
    ).first()


def snapshot_persona(session: Session, persona_id: str, reason: str | None) -> PersonaVersion:
    """记录当前人设为新版本（版本号 = 已有最大版本 + 1），并同步 persona.version。"""
    persona = _get_persona(session, persona_id)
    latest = _latest_version(session, persona_id)
    version = PersonaVersion(
        persona_id=persona_id,
        version=(latest.version if latest else 0) + 1,
        snapshot=_build_snapshot(session, persona),
        reason=reason,
    )
    persona.version = version.version
    session.add(version)
    session.add(persona)
    session.commit()
    session.refresh(version)
    return version


def rollback_persona(session: Session, persona_id: str, version: int) -> Persona:
    """把人设恢复到指定版本的内容；历史全部保留，回滚本身会生成一个新版本。"""
    persona = _get_persona(session, persona_id)
    target = session.exec(
        select(PersonaVersion).where(
            PersonaVersion.persona_id == persona_id, PersonaVersion.version == version
        )
    ).first()
    if target is None:
        raise VersionNotFoundError(f"找不到版本 {version}，请从版本列表里选择已有的版本。")
    snap = target.snapshot

    # 有未记录的改动时先备份，避免回滚把它们悄悄丢掉
    latest = _latest_version(session, persona_id)
    if latest is None or latest.snapshot != _build_snapshot(session, persona):
        snapshot_persona(session, persona_id, "回滚前自动备份")

    for field_name in _PERSONA_FIELDS:
        setattr(persona, field_name, snap["persona"][field_name])
    session.add(persona)

    for old in session.exec(select(PersonaTrait).where(PersonaTrait.persona_id == persona_id)):
        session.delete(old)
    for old in session.exec(select(StyleExemplar).where(StyleExemplar.persona_id == persona_id)):
        session.delete(old)
    profile = session.get(StyleProfile, persona_id)
    if profile is not None:
        session.delete(profile)
    session.flush()

    for t in snap["traits"]:
        session.add(PersonaTrait(persona_id=persona_id, **t))
    for x in snap["exemplars"]:
        fields = {k: v for k, v in x.items() if k not in ("embedding", "confirmed")}
        # 旧快照没有 confirmed 字段：只有用户亲口给出的例句按已确认恢复，其余按未确认
        confirmed = x.get("confirmed", x.get("source_type") == SourceType.USER_TOLD.value)
        session.add(
            StyleExemplar(
                persona_id=persona_id,
                **fields,
                confirmed=confirmed,
                embedding=_unb64(x["embedding"]),
            )
        )
    if snap["style_profile"] is not None:
        session.add(StyleProfile(persona_id=persona_id, **snap["style_profile"]))
    session.commit()

    snapshot_persona(session, persona_id, f"回滚到版本 {version}")
    session.refresh(persona)
    return persona
