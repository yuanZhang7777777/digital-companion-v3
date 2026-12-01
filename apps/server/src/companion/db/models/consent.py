"""合规授权记录与应用设置。"""

from datetime import datetime

from sqlalchemy import JSON, Column, Index, String
from sqlmodel import Field, SQLModel

from .base import AgeGroup, ArchiveReason, ConsentSubject, ProviderKind, fk_field, new_id, utcnow


class ConsentRecord(SQLModel, table=True):
    __tablename__ = "consent_record"

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id")
    subject_type: str = ConsentSubject.SELF.value
    statement_text: str
    # 同意语音存档路径
    evidence_path: str | None = None
    recorded_at: datetime = Field(default_factory=utcnow)
    revoked_at: datetime | None = None
    # 服务端固定授权文案的版本号
    statement_version: str = "v1"
    # 已确认对象不是公众人物
    not_public_figure_confirmed: bool = False


class ConsentArchive(SQLModel, table=True):
    """授权留存归档：无外键，撤销或删除人物后仍保留证据。"""

    __tablename__ = "consent_archive"

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = Field(index=True)
    persona_name: str
    consent_snapshot: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    # revoked | persona_deleted
    reason: str = ArchiveReason.REVOKED.value
    archived_at: datetime = Field(default_factory=utcnow)


class DeclarationRecord(SQLModel, table=True):
    """年龄声明历史：当前状态取最新一条，历史不删除。"""

    __tablename__ = "declaration_record"

    id: str = Field(default_factory=new_id, primary_key=True)
    # adult | minor
    age_group: str = AgeGroup.ADULT.value
    agreed: bool = False
    # minor 改回 adult 需显式确认时为 True
    is_downgrade_confirmation: bool = False
    emergency_contact: str | None = None
    note: str | None = None
    created_at: datetime = Field(default_factory=utcnow, index=True)


class CloudConsent(SQLModel, table=True):
    """云端处理同意：记录服务商域名与数据类别，撤销只写 revoked_at。"""

    __tablename__ = "cloud_consent"
    __table_args__ = (Index("ix_cloud_consent_kind_host", "provider_kind", "host"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    # llm | embedding | tts | asr
    provider_kind: str = ProviderKind.LLM.value
    host: str
    data_categories: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    granted_at: datetime = Field(default_factory=utcnow)
    revoked_at: datetime | None = None


class AppSetting(SQLModel, table=True):
    """键值设置，如年龄声明结果。"""

    __tablename__ = "app_setting"

    key: str = Field(sa_column=Column(String, primary_key=True))
    value: dict | list | str | int | float | bool | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
