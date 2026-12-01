"""L2 人生经历、L4 关系记忆、L5 动态记忆。"""

from datetime import datetime

from sqlalchemy import JSON, Column, Float, Index, LargeBinary
from sqlmodel import Field, SQLModel

from .base import RelKind, SourceType, fk_field, new_id, utcnow


class LifeEvent(SQLModel, table=True):
    __tablename__ = "life_event"
    __table_args__ = (Index("ix_life_event_persona_year", "persona_id", "year_from"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id", index=False)
    # 模糊时间保留原话；year_from/year_to 仅供排序
    when_text: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    place: str | None = None
    people: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    summary: str
    emotion: str | None = None
    importance: int = Field(default=3, ge=1, le=5)
    source_type: str = SourceType.USER_TOLD.value
    source_ref: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, sa_column=Column(Float, nullable=False))
    confirmed: bool = False
    # 用户明确否定（记错了）的条目，检索时必须排除
    rejected: bool = False
    embedding: bytes | None = Field(default=None, sa_column=Column(LargeBinary, nullable=True))


class RelationshipMemory(SQLModel, table=True):
    __tablename__ = "relationship_memory"
    __table_args__ = (Index("ix_relmem_persona_user", "persona_id", "user_id"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id", index=False)
    user_id: str = "local"
    text: str
    kind: str = RelKind.SHARED_MEMORY.value
    source_type: str = SourceType.USER_TOLD.value
    confirmed: bool = True
    embedding: bytes | None = Field(default=None, sa_column=Column(LargeBinary, nullable=True))


class MemoryFact(SQLModel, table=True):
    __tablename__ = "memory_fact"
    __table_args__ = (Index("ix_memfact_persona_user", "persona_id", "user_id"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id", index=False)
    user_id: str = "local"
    text: str
    category: str = "general"
    # 消息被删除时只清空引用，不删事实
    source_message_id: str | None = fk_field("message.id", nullable=True, ondelete="SET NULL")
    confidence: float = Field(default=0.6, ge=0.0, le=1.0, sa_column=Column(Float, nullable=False))
    confirmed: bool = False
    # 用户明确否定的事实，检索时必须排除
    rejected: bool = False
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    embedding: bytes | None = Field(default=None, sa_column=Column(LargeBinary, nullable=True))
    created_at: datetime = Field(default_factory=utcnow)
