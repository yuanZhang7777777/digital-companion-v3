"""模型公共定义：枚举、主键与时间工具，以及外键列的构造辅助。"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Column, ForeignKey, String
from sqlmodel import Field


class SourceType(StrEnum):
    USER_TOLD = "user_told"
    CHAT_LOG = "chat_log"
    AUDIO_TRANSCRIPT = "audio_transcript"
    PHOTO = "photo"
    LLM_INFERRED = "llm_inferred"
    CONVERSATION = "conversation"


class TraitKind(StrEnum):
    BEHAVIOR = "behavior"
    VALUE = "value"
    PREFERENCE = "preference"
    BOUNDARY = "boundary"
    NEVER_SAY = "never_say"
    CATCHPHRASE = "catchphrase"


class RelKind(StrEnum):
    SHARED_MEMORY = "shared_memory"
    NICKNAME = "nickname"
    INSIDE_JOKE = "inside_joke"
    COMFORT_STYLE = "comfort_style"


class PersonaStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ConsentSubject(StrEnum):
    SELF = "self"
    LIVING_OTHER = "living_other"
    AUTHORIZED_REPRESENTATIVE = "authorized_representative"


class AgeGroup(StrEnum):
    ADULT = "adult"
    MINOR = "minor"


class ProviderKind(StrEnum):
    LLM = "llm"
    EMBEDDING = "embedding"
    TTS = "tts"
    ASR = "asr"


class ArchiveReason(StrEnum):
    REVOKED = "revoked"
    PERSONA_DELETED = "persona_deleted"


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    """带时区的 UTC 时间（新版 SQLModel 的 datetime 列要求带时区）。"""
    return datetime.now(UTC)


def fk_field(
    target: str,
    *,
    primary_key: bool = False,
    nullable: bool = False,
    index: bool = True,
    ondelete: str = "CASCADE",
) -> Any:
    """外键字段，删除父记录时按 ondelete 处理（默认级联）。"""
    return Field(
        sa_column=Column(
            String,
            ForeignKey(target, ondelete=ondelete),
            primary_key=primary_key,
            nullable=nullable,
            index=index and not primary_key,
        )
    )
