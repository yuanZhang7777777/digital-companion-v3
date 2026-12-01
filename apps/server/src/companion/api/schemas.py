"""请求与响应模型。响应模型不含 embedding 等内部字段。"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from companion.db.models import (
    ConsentSubject,
    PersonaStatus,
    SourceType,
    TraitKind,
)


class _In(BaseModel):
    """请求体基类：字符串自动去除首尾空白。"""

    model_config = ConfigDict(str_strip_whitespace=True)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- 授权
class ConsentIn(_In):
    """授权声明（quick / 完整创建的请求体里内嵌，或单独 POST /personas/{id}/consent）。

    二选一：accepted_text_version 填当前服务端授权文案版本（见 GET /api/consent/statement），
    或自带 statement（不少于 10 字）。not_public_figure_confirmed 必须为 true，否则 400。
    """

    subject_type: ConsentSubject
    statement: str | None = Field(default=None, max_length=2000)
    # 与数据库字段同名的别名
    statement_text: str | None = Field(default=None, max_length=2000)
    accepted_text_version: str | None = Field(default=None, max_length=20)
    not_public_figure_confirmed: bool | None = None
    # 授权被撤销后重新授权时必须为 true（显式再确认）
    reconfirm_after_revoke: bool = False

    @property
    def text(self) -> str:
        return (self.statement or self.statement_text or "").strip()


class ConsentStatementOut(BaseModel):
    """服务端固定授权文案及其版本号。"""

    version: str
    text: str
    min_custom_length: int


class ConsentOut(_Out):
    id: str
    persona_id: str
    subject_type: str
    statement_text: str
    statement_version: str
    not_public_figure_confirmed: bool
    evidence_path: str | None
    recorded_at: datetime
    revoked_at: datetime | None


# ---------------------------------------------------------------- 人物
class PersonaCreate(_In):
    name: str = Field(min_length=1, max_length=50)
    relation_to_user: str = Field(min_length=1, max_length=30)
    call_user_as: str = Field(min_length=1, max_length=30)
    birth_year: int | None = Field(default=None, ge=1000, le=2200)
    hometown: str | None = Field(default=None, max_length=100)
    occupation: str | None = Field(default=None, max_length=100)
    dialect: str | None = Field(default=None, max_length=100)
    # 缺省时接口返回 400（而不是 422），明确提示必须声明授权
    consent: ConsentIn | None = None


class PersonaQuickCreate(_In):
    name: str = Field(min_length=1, max_length=50)
    relation_to_user: str = Field(min_length=1, max_length=30)
    call_user_as: str = Field(min_length=1, max_length=30)
    tags: list[str] = Field(default_factory=list, max_length=20)
    catchphrase: str | None = Field(default=None, max_length=200)
    consent: ConsentIn | None = None


class PersonaUpdate(_In):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    relation_to_user: str | None = Field(default=None, min_length=1, max_length=30)
    call_user_as: str | None = Field(default=None, min_length=1, max_length=30)
    birth_year: int | None = Field(default=None, ge=1000, le=2200)
    hometown: str | None = Field(default=None, max_length=100)
    occupation: str | None = Field(default=None, max_length=100)
    dialect: str | None = Field(default=None, max_length=100)
    status: PersonaStatus | None = None


class PersonaOut(_Out):
    id: str
    name: str
    relation_to_user: str
    call_user_as: str
    birth_year: int | None
    hometown: str | None
    occupation: str | None
    dialect: str | None
    avatar_path: str | None
    voice_id: str | None
    status: str
    version: int
    created_at: datetime
    updated_at: datetime


class TraitIn(_In):
    kind: TraitKind = TraitKind.BEHAVIOR
    text: str = Field(min_length=1, max_length=500)
    source_type: SourceType = SourceType.USER_TOLD


class TraitOut(_Out):
    id: str
    persona_id: str
    kind: str
    text: str
    source_type: str
    confirmed: bool


class PersonaDetail(PersonaOut):
    traits: list[TraitOut] = Field(default_factory=list)
    consent: ConsentOut | None = None


class VersionOut(_Out):
    id: str
    persona_id: str
    version: int
    reason: str | None
    created_at: datetime


# ---------------------------------------------------------------- 人生经历
class LifeEventIn(_In):
    summary: str = Field(min_length=1, max_length=1000)
    when_text: str | None = Field(default=None, max_length=100)
    year_from: int | None = Field(default=None, ge=1000, le=2200)
    year_to: int | None = Field(default=None, ge=1000, le=2200)
    place: str | None = Field(default=None, max_length=100)
    people: list[str] = Field(default_factory=list, max_length=30)
    emotion: str | None = Field(default=None, max_length=50)
    importance: int = Field(default=3, ge=1, le=5)
    source_type: SourceType = SourceType.USER_TOLD
    source_ref: str | None = Field(default=None, max_length=200)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    # 缺省：用户亲口讲述（user_told）直接确认，其余来源留待用户确认
    confirmed: bool | None = None


class LifeEventUpdate(_In):
    summary: str | None = Field(default=None, min_length=1, max_length=1000)
    when_text: str | None = Field(default=None, max_length=100)
    year_from: int | None = Field(default=None, ge=1000, le=2200)
    year_to: int | None = Field(default=None, ge=1000, le=2200)
    place: str | None = Field(default=None, max_length=100)
    people: list[str] | None = Field(default=None, max_length=30)
    emotion: str | None = Field(default=None, max_length=50)
    importance: int | None = Field(default=None, ge=1, le=5)
    confirmed: bool | None = None


class LifeEventOut(_Out):
    id: str
    persona_id: str
    when_text: str | None
    year_from: int | None
    year_to: int | None
    place: str | None
    people: list[str]
    summary: str
    emotion: str | None
    importance: int
    source_type: str
    source_ref: str | None
    confidence: float
    confirmed: bool


# ---------------------------------------------------------------- 对话
class ConversationCreate(_In):
    title: str | None = Field(default=None, max_length=100)


class ConversationOut(_Out):
    id: str
    persona_id: str
    title: str | None
    summary: str | None
    created_at: datetime


class MessageIn(BaseModel):
    content: str = Field(max_length=4000)


class MessageOut(_Out):
    id: str
    conversation_id: str
    role: str
    content: str
    emotion: str | None
    events: Any
    created_at: datetime


class SendMessageOut(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut
    reply_mode: str
    candidates: list[dict[str, Any]]
    crisis: bool
    ai_label: str


class FeedbackIn(_In):
    kind: str = Field(pattern="^(not_like_him|wrong_fact)$")
    note: str | None = Field(default=None, max_length=500)
    correct_text: str | None = Field(default=None, max_length=1000)
    # 只修正其中几条引用资料；缺省为该回复引用的全部事实
    target_ids: list[str] | None = None


# ---------------------------------------------------------------- 向导
class DeclarationIn(BaseModel):
    age_group: str = Field(pattern="^(adult|minor)$")
    agreed: bool
    # 未成年人必填：监护人姓名与电话
    emergency_contact: str | None = Field(default=None, max_length=100)
    # 从 minor 改回 adult 时必须为 true，并会写一条“降级确认”记录
    confirm_downgrade: bool = False


class DeclarationOut(BaseModel):
    declaration_done: bool
    age_group: str | None
    minor_mode: bool
    emergency_contact: str | None = None
    recorded_at: datetime | None = None


class DeclarationHistoryItem(_Out):
    id: str
    age_group: str
    agreed: bool
    is_downgrade_confirmation: bool
    emergency_contact: str | None
    created_at: datetime


class CloudConsentIn(BaseModel):
    """云端处理同意：对哪个服务商域名、哪几类数据同意。"""

    provider_kind: str = Field(default="llm", pattern="^(llm|embedding|tts|asr)$")
    # 服务商域名，也可直接填完整的 Base URL，服务端会取出主机名
    host: str = Field(min_length=1, max_length=255)
    data_categories: list[str] = Field(min_length=1, max_length=20)


class CloudConsentOut(_Out):
    id: str
    provider_kind: str
    host: str
    data_categories: list[str]
    granted_at: datetime
    revoked_at: datetime | None


class CloudHostStatus(BaseModel):
    """当前配置下会外发数据的主机及其同意状态。"""

    provider_kind: str
    host: str
    consented: bool


class DataDeleteIn(BaseModel):
    """清空全部数据的确认：confirm 必须等于 api/data.py 的 DELETE_ALL_PHRASE。"""

    confirm: str


class SetupConfigIn(_In):
    llm_provider: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    tts_provider: str | None = None
    asr_provider: str | None = None
    embedding_provider: str | None = None


class ProviderTestIn(BaseModel):
    kind: str
    name: str
    config: dict[str, Any] | None = None
