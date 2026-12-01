"""模型层测试：建表、级联删除、embedding 往返、配置合并、注册表。"""

import json

import numpy as np
import pytest
from sqlalchemy import inspect
from sqlmodel import Session, SQLModel, col, select

from companion.config import Settings, get_settings, save_user_config
from companion.db.engine import get_engine
from companion.db.models import (
    AgeGroup,
    AppSetting,
    ArchiveReason,
    CloudConsent,
    ConsentArchive,
    ConsentRecord,
    ConsentSubject,
    Conversation,
    DeclarationRecord,
    LifeEvent,
    MemoryFact,
    Message,
    MessageRole,
    Persona,
    PersonaTrait,
    PersonaVersion,
    ProviderKind,
    RelationshipMemory,
    SourceType,
    StyleExemplar,
    StyleProfile,
    TraitKind,
)
from companion.providers import ProviderNotFoundError, ProviderRequires, get, register, registry
from companion.providers.registry import list_providers


def _make_persona(session: Session) -> Persona:
    persona = Persona(name="外婆", relation_to_user="外婆", call_user_as="乖孙")
    session.add(persona)
    session.commit()
    session.refresh(persona)
    return persona


def test_tables_created(session: Session) -> None:
    tables = set(inspect(get_engine()).get_table_names())
    assert tables == set(SQLModel.metadata.tables)
    assert {"persona", "life_event", "app_setting", "persona_version"} <= tables


def test_embedding_bytes_roundtrip(session: Session) -> None:
    persona = _make_persona(session)
    vec = [0.1, -0.5, 3.25, 0.0]
    raw = np.asarray(vec, dtype="<f4").tobytes()
    ev = LifeEvent(persona_id=persona.id, summary="八十年代初去了县城", embedding=raw)
    session.add(ev)
    session.commit()
    session.expire_all()
    loaded = session.get(LifeEvent, ev.id)
    assert loaded is not None
    assert isinstance(loaded.embedding, bytes)
    assert np.allclose(np.frombuffer(loaded.embedding, dtype="<f4"), vec)


def test_life_event_defaults_and_json(session: Session) -> None:
    persona = _make_persona(session)
    ev = LifeEvent(
        persona_id=persona.id,
        summary="在厂里学会了开车",
        when_text="大概八十年代初",
        year_from=1980,
        year_to=1983,
        people=["老张", "师傅"],
    )
    session.add(ev)
    session.commit()
    session.expire_all()
    loaded = session.get(LifeEvent, ev.id)
    assert loaded is not None
    assert loaded.people == ["老张", "师傅"]
    assert loaded.confirmed is False
    assert loaded.importance == 3
    assert loaded.source_type == SourceType.USER_TOLD
    assert loaded.confidence == 1.0


def test_cascade_delete_persona(session: Session) -> None:
    persona = _make_persona(session)
    pid = persona.id
    conv = Conversation(persona_id=pid)
    session.add(conv)
    session.commit()
    msg = Message(conversation_id=conv.id, role=MessageRole.USER, content="你好")
    session.add(msg)
    session.commit()
    session.add_all(
        [
            PersonaTrait(persona_id=pid, kind=TraitKind.NEVER_SAY, text="不说脏话"),
            StyleProfile(persona_id=pid, particles={"呀": 3}),
            StyleExemplar(persona_id=pid, text="慢慢来"),
            LifeEvent(persona_id=pid, summary="事件"),
            RelationshipMemory(persona_id=pid, text="一起钓鱼"),
            MemoryFact(persona_id=pid, text="用户喜欢吃面", source_message_id=msg.id),
            ConsentRecord(
                persona_id=pid, subject_type=ConsentSubject.SELF, statement_text="我同意"
            ),
            PersonaVersion(persona_id=pid, version=1, snapshot={"name": "外婆"}),
        ]
    )
    session.commit()

    session.delete(session.get(Persona, pid))
    session.commit()

    for model in (
        PersonaTrait,
        StyleProfile,
        StyleExemplar,
        LifeEvent,
        RelationshipMemory,
        MemoryFact,
        ConsentRecord,
        PersonaVersion,
        Conversation,
        Message,
    ):
        assert session.exec(select(model)).all() == [], model.__name__


def test_delete_message_keeps_fact(session: Session) -> None:
    persona = _make_persona(session)
    conv = Conversation(persona_id=persona.id)
    session.add(conv)
    session.commit()
    msg = Message(conversation_id=conv.id, content="我爱吃面")
    session.add(msg)
    session.commit()
    fact = MemoryFact(persona_id=persona.id, text="爱吃面", source_message_id=msg.id)
    session.add(fact)
    session.commit()

    session.delete(session.get(Message, msg.id))
    session.commit()
    session.expire_all()
    kept = session.get(MemoryFact, fact.id)
    assert kept is not None
    assert kept.source_message_id is None


def test_persona_version_unique(session: Session) -> None:
    from sqlalchemy.exc import IntegrityError

    persona = _make_persona(session)
    session.add(PersonaVersion(persona_id=persona.id, version=1))
    session.commit()
    session.add(PersonaVersion(persona_id=persona.id, version=1))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_app_setting_json(session: Session) -> None:
    session.add(AppSetting(key="declaration", value={"age_group": "adult", "agreed": True}))
    session.commit()
    session.expire_all()
    loaded = session.get(AppSetting, "declaration")
    assert loaded is not None
    assert loaded.value == {"age_group": "adult", "agreed": True}


def test_settings_defaults_and_config_json(
    db_url: str, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("COMPANION_DATABASE_URL")
    get_settings.cache_clear()
    assert get_settings().database_url.endswith("/companion.db")
    assert get_settings().llm_provider == "echo"

    save_user_config({"llm_provider": "openai_compat", "llm_model": "m1"})
    assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["llm_model"] == "m1"
    assert get_settings().llm_provider == "openai_compat"

    # 环境变量优先于 config.json
    monkeypatch.setenv("COMPANION_LLM_PROVIDER", "echo")
    assert Settings().llm_provider == "echo"
    assert Settings().llm_model == "m1"


def test_registry_unknown_name_lists_available() -> None:
    class _Dummy:
        requires = ProviderRequires(gpu=False, network=False, license_note="test")

        def __init__(self, settings: Settings) -> None:
            self.settings = settings

    register("llm", "dummy_for_test", _Dummy)
    try:
        settings = Settings()
        assert isinstance(get("llm", "dummy_for_test", settings), _Dummy)
        infos = {i.name: i for i in list_providers("llm")}
        assert infos["dummy_for_test"].requires.license_note == "test"

        with pytest.raises(ProviderNotFoundError) as exc:
            get("llm", "nope", settings)
    finally:
        registry._factories["llm"].pop("dummy_for_test", None)
        registry._requires["llm"].pop("dummy_for_test", None)
    assert "dummy_for_test" in str(exc.value)
    assert "可用名称" in str(exc.value)


def test_rejected_and_confirmed_defaults(session: Session) -> None:
    """审查：被用户否定的条目需 rejected 标记；例句默认视为用户亲手写入。"""
    persona = _make_persona(session)
    ev = LifeEvent(persona_id=persona.id, summary="在上海做木工")
    fact = MemoryFact(persona_id=persona.id, text="用户喜欢吃面")
    ex = StyleExemplar(persona_id=persona.id, text="慢慢来")
    inferred = StyleExemplar(
        persona_id=persona.id,
        text="推断的口吻",
        source_type=SourceType.LLM_INFERRED,
        confirmed=False,
    )
    session.add_all([ev, fact, ex, inferred])
    session.commit()
    session.expire_all()
    assert session.get(LifeEvent, ev.id).rejected is False  # type: ignore[union-attr]
    assert session.get(MemoryFact, fact.id).rejected is False  # type: ignore[union-attr]
    assert session.get(StyleExemplar, ex.id).confirmed is True  # type: ignore[union-attr]
    assert session.get(StyleExemplar, inferred.id).confirmed is False  # type: ignore[union-attr]
    ev.rejected = True
    session.add(ev)
    session.commit()
    session.expire_all()
    assert session.get(LifeEvent, ev.id).rejected is True  # type: ignore[union-attr]


def test_consent_record_new_fields_defaults(session: Session) -> None:
    persona = _make_persona(session)
    rec = ConsentRecord(persona_id=persona.id, statement_text="我同意")
    session.add(rec)
    session.commit()
    session.expire_all()
    loaded = session.get(ConsentRecord, rec.id)
    assert loaded is not None
    assert loaded.statement_version == "v1"
    assert loaded.not_public_figure_confirmed is False


def test_consent_archive_survives_persona_delete(session: Session) -> None:
    """审查：删除人物会级联删掉授权记录，留存证据须另存且不随人物删除。"""
    persona = _make_persona(session)
    pid = persona.id
    session.add(ConsentRecord(persona_id=pid, statement_text="我同意"))
    session.commit()
    session.add(
        ConsentArchive(
            persona_id=pid,
            persona_name=persona.name,
            consent_snapshot={"statement_text": "我同意", "statement_version": "v1"},
            reason=ArchiveReason.PERSONA_DELETED,
        )
    )
    session.commit()

    session.delete(session.get(Persona, pid))
    session.commit()

    assert session.exec(select(ConsentRecord)).all() == []
    archives = session.exec(select(ConsentArchive)).all()
    assert len(archives) == 1
    assert archives[0].persona_id == pid
    assert archives[0].persona_name == "外婆"
    assert archives[0].consent_snapshot["statement_version"] == "v1"
    assert archives[0].reason == ArchiveReason.PERSONA_DELETED
    assert archives[0].archived_at.tzinfo is not None


def test_declaration_record_history_and_defaults(session: Session) -> None:
    """声明当前状态取最新一条，历史保留。"""
    first = DeclarationRecord(age_group=AgeGroup.MINOR, agreed=True, emergency_contact="妈妈 138")
    session.add(first)
    session.commit()
    second = DeclarationRecord(
        age_group=AgeGroup.ADULT, agreed=True, is_downgrade_confirmation=True, note="已满18岁"
    )
    session.add(second)
    session.commit()
    rows = session.exec(select(DeclarationRecord).order_by(col(DeclarationRecord.created_at))).all()
    assert len(rows) == 2
    assert rows[0].is_downgrade_confirmation is False
    assert rows[0].emergency_contact == "妈妈 138"
    assert rows[0].note is None
    assert rows[-1].age_group == AgeGroup.ADULT
    assert rows[-1].is_downgrade_confirmation is True


def test_cloud_consent_json_and_revoke(session: Session) -> None:
    cc = CloudConsent(
        provider_kind=ProviderKind.LLM,
        host="api.example.com",
        data_categories=["chat", "persona_profile"],
    )
    session.add(cc)
    session.commit()
    session.expire_all()
    loaded = session.get(CloudConsent, cc.id)
    assert loaded is not None
    assert loaded.data_categories == ["chat", "persona_profile"]
    assert loaded.revoked_at is None
    assert loaded.granted_at.tzinfo is not None


def test_new_tables_registered(session: Session) -> None:
    tables = set(inspect(get_engine()).get_table_names())
    assert {"consent_archive", "declaration_record", "cloud_consent"} <= tables
    # 归档表无外键，才不会随人物删除
    assert inspect(get_engine()).get_foreign_keys("consent_archive") == []
