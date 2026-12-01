"""人物主表及 L1/L3 相关表。"""

from datetime import datetime

from sqlalchemy import JSON, Column, Float, LargeBinary, UniqueConstraint
from sqlmodel import Field, SQLModel

from .base import PersonaStatus, SourceType, TraitKind, fk_field, new_id, utcnow


class Persona(SQLModel, table=True):
    __tablename__ = "persona"

    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    relation_to_user: str
    call_user_as: str
    birth_year: int | None = None
    hometown: str | None = None
    occupation: str | None = None
    dialect: str | None = None
    avatar_path: str | None = None
    voice_id: str | None = None
    status: str = PersonaStatus.DRAFT.value
    version: int = 1
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow, sa_column_kwargs={"onupdate": utcnow})


class PersonaTrait(SQLModel, table=True):
    __tablename__ = "persona_trait"

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id")
    kind: str = TraitKind.BEHAVIOR.value
    text: str
    source_type: str = SourceType.USER_TOLD.value
    confirmed: bool = True


class StyleProfile(SQLModel, table=True):
    __tablename__ = "style_profile"

    persona_id: str = fk_field("persona.id", primary_key=True)
    avg_sentence_len: float | None = Field(default=None, sa_column=Column(Float, nullable=True))
    particles: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    punctuation_habits: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    emoji_rate: float | None = Field(default=None, sa_column=Column(Float, nullable=True))
    updated_at: datetime = Field(default_factory=utcnow, sa_column_kwargs={"onupdate": utcnow})


class StyleExemplar(SQLModel, table=True):
    __tablename__ = "style_exemplar"

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id")
    context: str | None = None
    text: str
    source_type: str = SourceType.USER_TOLD.value
    source_ref: str | None = None
    # 用户亲手写入为 True；llm_inferred/audio_transcript/chat_log 来源由调用方显式置 False
    confirmed: bool = True
    # float32 小端字节，见 vectorstore 的 encode_vec/decode_vec
    embedding: bytes | None = Field(default=None, sa_column=Column(LargeBinary, nullable=True))


class PersonaVersion(SQLModel, table=True):
    __tablename__ = "persona_version"
    __table_args__ = (UniqueConstraint("persona_id", "version", name="uq_persona_version"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id")
    version: int
    snapshot: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
    reason: str | None = None
