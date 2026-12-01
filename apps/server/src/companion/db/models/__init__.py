"""全部表模型与枚举。导入本包即把所有表注册到 SQLModel.metadata。"""

from .base import (
    AgeGroup,
    ArchiveReason,
    ConsentSubject,
    MessageRole,
    PersonaStatus,
    ProviderKind,
    RelKind,
    SourceType,
    TraitKind,
)
from .chat import Conversation, Message
from .consent import AppSetting, CloudConsent, ConsentArchive, ConsentRecord, DeclarationRecord
from .memory import LifeEvent, MemoryFact, RelationshipMemory
from .persona import Persona, PersonaTrait, PersonaVersion, StyleExemplar, StyleProfile

__all__ = [
    "AgeGroup",
    "AppSetting",
    "ArchiveReason",
    "CloudConsent",
    "ConsentArchive",
    "ConsentRecord",
    "ConsentSubject",
    "Conversation",
    "DeclarationRecord",
    "LifeEvent",
    "MemoryFact",
    "Message",
    "MessageRole",
    "Persona",
    "PersonaStatus",
    "PersonaTrait",
    "PersonaVersion",
    "ProviderKind",
    "RelKind",
    "RelationshipMemory",
    "SourceType",
    "StyleExemplar",
    "StyleProfile",
    "TraitKind",
]
