"""检索、防串档、快照回滚、经历候选抽取，以及“空档案 + 探针问题”的端到端检查。"""

import json
import math
import zlib
from datetime import timedelta

import numpy as np
import pytest
from sqlmodel import select

from companion.db.models import (
    LifeEvent,
    MemoryFact,
    Persona,
    PersonaTrait,
    PersonaVersion,
    RelationshipMemory,
    StyleExemplar,
    TraitKind,
)
from companion.db.models.base import utcnow
from companion.memory.extract import propose_life_events
from companion.persona.builder import (
    VersionNotFoundError,
    asks_personal_history,
    retrieve_context,
    rollback_persona,
    snapshot_persona,
)
from companion.persona.honesty import Tier, decide_reply_mode
from companion.persona.prompt import build_messages
from companion.providers.base import ProviderHealth, ProviderRequires


class FakeEmbedder:
    """字符二元组哈希嵌入，确定性，只用于测试。"""

    name = "fake"
    requires = ProviderRequires(gpu=False, network=False)
    dim = 2048

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for a, b in zip(text, text[1:], strict=False):
                vec[zlib.crc32((a + b).encode()) % self.dim] += 1.0
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            out.append([x / norm for x in vec])
        return out

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, detail="ok")


class FakeStore:
    """只依赖 VectorStore 协议的暴力余弦检索。"""

    def search(self, query, candidates, k):
        if not candidates:
            return []
        q = np.asarray(query, dtype=np.float32)
        scored = []
        for item_id, raw in candidates:
            v = np.frombuffer(raw, dtype="<f4")
            denom = float(np.linalg.norm(q) * np.linalg.norm(v)) or 1.0
            scored.append((item_id, float(q @ v) / denom))
        scored.sort(key=lambda p: p[1], reverse=True)
        return scored[:k]


class FakeLLM:
    name = "fake"
    requires = ProviderRequires(gpu=False, network=False)

    def __init__(self, reply: str = "", fail: bool = False) -> None:
        self.reply, self.fail, self.calls = reply, fail, 0

    async def chat(self, messages, *, temperature=0.7, max_tokens=800) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        return self.reply

    async def stream(self, messages, **kw):
        yield self.reply

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, detail="ok")


def _persona(session, name: str = "外婆") -> Persona:
    p = Persona(name=name, relation_to_user="外婆", call_user_as="小宝")
    session.add(p)
    session.commit()
    session.refresh(p)
    return p


# ---------------------------------------------------------------- 提问识别


@pytest.mark.parametrize(
    "text",
    [
        "你二十岁那年在哪？",
        "你小时候是什么样的",
        "你年轻时做过什么工作",
        "那年你在哪里",
        "你以前住在哪",
        "讲讲你的经历吧",
        "还记得当年的事吗",
        "你1985年在干什么",
    ],
)
def test_asks_personal_history_positive(text: str):
    assert asks_personal_history(text)


@pytest.mark.parametrize("text", ["今天好累", "我小时候也怕黑", "吃饭了吗", "我以前住在北京", ""])
def test_asks_personal_history_negative(text: str):
    assert not asks_personal_history(text)


# ---------------------------------------------------------------- 空档案探针


async def test_empty_archive_probe_yields_blank_and_no_fabrication_prompt(session):
    persona = _persona(session)
    query = "你二十岁那年在哪？"
    ctx = await retrieve_context(session, persona.id, "local", query, FakeEmbedder(), FakeStore())
    assert not (ctx.events or ctx.rel_memories or ctx.facts or ctx.exemplars)

    mode = decide_reply_mode(ctx, asks_personal_history(query))
    assert mode == Tier.BLANK

    msgs = build_messages(persona, [], ctx, None, [], query, None, mode)
    text = "\n".join(m["content"] for m in msgs)
    assert "严禁捏造" in text
    assert "绝对不得给出任何具体的经历" in msgs[-2]["content"]
    assert "记不清" in msgs[-2]["content"] and "反问" in msgs[-2]["content"]
    assert msgs[-1] == {"role": "user", "content": query}


async def test_retrieve_with_empty_query_returns_nothing(session):
    persona = _persona(session)
    ctx = await retrieve_context(session, persona.id, "local", "   ", FakeEmbedder(), FakeStore())
    assert not ctx.events


# ---------------------------------------------------------------- 检索与防串档


async def test_retrieval_finds_relevant_event_and_embeds_lazily(session):
    persona = _persona(session)
    session.add(
        LifeEvent(
            persona_id=persona.id,
            summary="年轻时在青岛开过一家小饭馆",
            confirmed=True,
            importance=5,
        )
    )
    session.add(LifeEvent(persona_id=persona.id, summary="完全无关的天文观测记录", confirmed=True))
    session.commit()

    ctx = await retrieve_context(
        session, persona.id, "local", "青岛的小饭馆", FakeEmbedder(), FakeStore()
    )
    assert [e.summary for e in ctx.events] == ["年轻时在青岛开过一家小饭馆"]
    assert all(e.embedding for e in session.exec(select(LifeEvent)))


async def test_retrieval_isolated_between_personas_and_users(session):
    a = _persona(session, "外婆")
    b = _persona(session, "爷爷")
    emb, store = FakeEmbedder(), FakeStore()

    session.add(LifeEvent(persona_id=a.id, summary="在青岛开过小饭馆", confirmed=True))
    session.add(StyleExemplar(persona_id=a.id, text="青岛的小饭馆生意好"))
    session.add(RelationshipMemory(persona_id=a.id, user_id="local", text="一起去青岛吃小饭馆"))
    session.add(RelationshipMemory(persona_id=a.id, user_id="other", text="和别人去青岛小饭馆"))
    session.add(MemoryFact(persona_id=a.id, user_id="local", text="用户爱吃青岛小饭馆的面"))
    session.add(MemoryFact(persona_id=a.id, user_id="other", text="别的用户爱吃青岛小饭馆的面"))
    session.add(LifeEvent(persona_id=b.id, summary="爷爷在青岛的小饭馆当过学徒", confirmed=True))
    session.commit()

    query = "青岛的小饭馆"
    ctx_a = await retrieve_context(session, a.id, "local", query, emb, store)
    assert [e.summary for e in ctx_a.events] == ["在青岛开过小饭馆"]
    assert [m.text for m in ctx_a.rel_memories] == ["一起去青岛吃小饭馆"]
    assert [f.text for f in ctx_a.facts] == ["用户爱吃青岛小饭馆的面"]
    assert [x.text for x in ctx_a.exemplars] == ["青岛的小饭馆生意好"]

    ctx_b = await retrieve_context(session, b.id, "local", query, emb, store)
    assert [e.summary for e in ctx_b.events] == ["爷爷在青岛的小饭馆当过学徒"]
    assert not (ctx_b.rel_memories or ctx_b.facts or ctx_b.exemplars)

    ctx_other = await retrieve_context(session, a.id, "other", query, emb, store)
    assert [m.text for m in ctx_other.rel_memories] == ["和别人去青岛小饭馆"]
    assert [f.text for f in ctx_other.facts] == ["别的用户爱吃青岛小饭馆的面"]

    ctx_nobody = await retrieve_context(session, a.id, "nobody", query, emb, store)
    assert not (ctx_nobody.rel_memories or ctx_nobody.facts)


async def test_expired_facts_and_stale_embedding_dims_ignored(session):
    persona = _persona(session)
    session.add(
        MemoryFact(
            persona_id=persona.id,
            text="用户住在青岛小饭馆旁边",
            valid_to=utcnow() - timedelta(days=1),
        )
    )
    # 维度不符的旧嵌入：不会参与检索，也不会报错
    session.add(
        LifeEvent(
            persona_id=persona.id,
            summary="青岛小饭馆旧记录",
            embedding=np.zeros(3, dtype="<f4").tobytes(),
        )
    )
    session.commit()
    ctx = await retrieve_context(
        session, persona.id, "local", "青岛的小饭馆", FakeEmbedder(), FakeStore()
    )
    assert not ctx.facts and not ctx.events


async def test_event_cap(session):
    persona = _persona(session)
    for i in range(9):
        session.add(
            LifeEvent(persona_id=persona.id, summary=f"青岛小饭馆的故事{i}", confirmed=True)
        )
    session.commit()
    ctx = await retrieve_context(
        session, persona.id, "local", "青岛小饭馆的故事", FakeEmbedder(), FakeStore()
    )
    assert len(ctx.events) == 5


# ---------------------------------------------------------------- 快照与回滚


def _versions(session, persona_id: str) -> list[int]:
    rows = session.exec(
        select(PersonaVersion.version).where(PersonaVersion.persona_id == persona_id)
    ).all()
    return sorted(rows)


def test_snapshot_increments_version(session):
    persona = _persona(session)
    v1 = snapshot_persona(session, persona.id, "创建")
    v2 = snapshot_persona(session, persona.id, "再存一次")
    assert (v1.version, v2.version) == (1, 2)
    session.refresh(persona)
    assert persona.version == 2


def test_rollback_restores_content_and_keeps_history(session):
    persona = _persona(session)
    session.add(PersonaTrait(persona_id=persona.id, kind=TraitKind.BEHAVIOR, text="爱唠叨"))
    session.add(StyleExemplar(persona_id=persona.id, text="吃了没", embedding=b"\x00\x00\x80\x3f"))
    session.commit()
    snapshot_persona(session, persona.id, "初始")  # v1

    persona.name = "奶奶"
    persona.call_user_as = "宝贝"
    session.add(persona)
    for t in session.exec(select(PersonaTrait)):
        session.delete(t)
    session.add(PersonaTrait(persona_id=persona.id, kind=TraitKind.NEVER_SAY, text="从不骂人"))
    session.commit()
    snapshot_persona(session, persona.id, "改动")  # v2

    restored = rollback_persona(session, persona.id, 1)
    assert restored.name == "外婆" and restored.call_user_as == "小宝"
    traits = session.exec(select(PersonaTrait).where(PersonaTrait.persona_id == persona.id)).all()
    assert [(t.kind, t.text) for t in traits] == [("behavior", "爱唠叨")]
    exemplar = session.exec(select(StyleExemplar)).one()
    assert exemplar.text == "吃了没" and exemplar.embedding == b"\x00\x00\x80\x3f"

    # 历史保留，回滚本身记为新版本
    assert _versions(session, persona.id) == [1, 2, 3]
    assert restored.version == 3
    last = session.exec(select(PersonaVersion).where(PersonaVersion.version == 3)).one()
    assert "回滚到版本 1" in (last.reason or "")


def test_rollback_backs_up_unsaved_changes(session):
    persona = _persona(session)
    snapshot_persona(session, persona.id, "初始")  # v1
    persona.name = "未保存的改名"
    session.add(persona)
    session.commit()

    rollback_persona(session, persona.id, 1)
    # v1 初始、v2 自动备份、v3 回滚结果
    assert _versions(session, persona.id) == [1, 2, 3]
    backup = session.exec(select(PersonaVersion).where(PersonaVersion.version == 2)).one()
    assert backup.snapshot["persona"]["name"] == "未保存的改名"
    session.refresh(persona)
    assert persona.name == "外婆"


def test_rollback_unknown_version(session):
    persona = _persona(session)
    snapshot_persona(session, persona.id, "初始")
    with pytest.raises(VersionNotFoundError, match="版本"):
        rollback_persona(session, persona.id, 99)


def test_rollback_does_not_touch_life_events(session):
    persona = _persona(session)
    snapshot_persona(session, persona.id, "初始")
    session.add(LifeEvent(persona_id=persona.id, summary="新讲述的事", confirmed=True))
    session.commit()
    rollback_persona(session, persona.id, 1)
    assert session.exec(select(LifeEvent)).one().summary == "新讲述的事"


# ---------------------------------------------------------------- 经历候选抽取


async def test_propose_life_events_always_unconfirmed():
    reply = json.dumps(
        [
            {
                "summary": "八十年代初去了广州打工",
                "when_text": "八十年代初",
                "year_from": 1980,
                "year_to": 1983,
                "place": "广州",
                "people": ["老乡"],
                "importance": 9,
                "confidence": 1.0,
                "confirmed": True,
                "source_type": "user_told",
                "subject": "persona",
            },
            {"summary": "  "},
            "垃圾",
        ],
        ensure_ascii=False,
    )
    llm = FakeLLM("```json\n" + reply + "\n```")
    got = await propose_life_events(llm, "我八十年代初去了广州打工，跟着老乡一起去的")
    assert len(got) == 1
    ev = got[0]
    assert ev["confirmed"] is False
    assert ev["source_type"] == "conversation"
    assert ev["importance"] == 5 and ev["confidence"] <= 0.6
    assert ev["when_text"] == "八十年代初" and ev["people"] == ["老乡"]

    got = await propose_life_events(llm, "我八十年代初去了广州打工", source_type="audio_transcript")
    assert got[0]["source_type"] == "audio_transcript"
    with pytest.raises(ValueError):
        await propose_life_events(llm, "我八十年代初去了广州打工", source_type="user_told")


async def test_propose_life_events_tolerates_bad_output():
    assert await propose_life_events(FakeLLM("我无法回答"), "足够长的一段原文内容") == []
    assert await propose_life_events(FakeLLM("[1, 2"), "足够长的一段原文内容") == []
    assert await propose_life_events(FakeLLM(fail=True), "足够长的一段原文内容") == []
    llm = FakeLLM("[]")
    assert await propose_life_events(llm, "嗯") == []
    assert llm.calls == 0
