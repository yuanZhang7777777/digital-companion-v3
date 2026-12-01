"""授权留存：服务端固定文案 + 版本号 + 非公众人物确认；撤销与删除时归档快照。"""

from dataclasses import dataclass
from typing import Any

from sqlmodel import Session, col, select

from companion.db.models import (
    ArchiveReason,
    ConsentArchive,
    ConsentRecord,
    ConsentSubject,
    Persona,
)
from companion.db.models.base import utcnow

# 服务端固定授权文案；改文案必须同时升版本号，旧记录保留当时的版本号
CONSENT_STATEMENT_VERSION = "v1"
CONSENT_STATEMENT_TEXT = (
    "我确认：我已取得被模拟者本人的同意，或已获得有权人的授权；"
    "被模拟者不是公众人物（本软件默认禁止克隆公众人物）；"
    "我了解对话内容由 AI 生成，仅用于个人陪伴，不会用来冒充真人。"
)
CONSENT_STATEMENT_MIN_LEN = 10

MSG_NOT_PUBLIC_FIGURE = (
    "请先确认被模拟者不是公众人物：本软件默认禁止克隆公众人物（明星、官员、网络名人等）。"
)
MSG_STATEMENT_NEEDED = (
    "请勾选并同意授权声明（accepted_text_version），或自行填写不少于 10 个字的授权声明。"
)
MSG_STATEMENT_TOO_SHORT = "授权声明太短，请至少写 10 个字，例如“我已取得本人同意并了解用途”。"
MSG_VERSION_MISMATCH = "授权声明的版本已更新，请重新阅读最新的授权声明后再确认。"
MSG_RECONFIRM_NEEDED = (
    "这个人物的授权曾被撤销。要重新授权，需要再次明确确认（reconfirm_after_revoke=true），"
    "撤销记录会一并保留。"
)


@dataclass(frozen=True)
class ResolvedConsent:
    statement_text: str
    statement_version: str


def resolve_consent(
    subject_type: str,
    statement: str | None,
    accepted_text_version: str | None,
    not_public_figure_confirmed: bool | None,
) -> ResolvedConsent:
    """校验授权输入并确定最终存档的文案与版本；不合规抛 ValueError（中文提示）。

    - 选了 accepted_text_version：必须等于当前版本，存档服务端固定文案；
    - 否则必须自带 >= 10 字的 statement，版本号记为“<当前版本>-custom”。
    """
    try:
        ConsentSubject(subject_type)
    except ValueError:
        allowed = "、".join(s.value for s in ConsentSubject)
        raise ValueError(f"授权主体类型无效，请选择：{allowed}。") from None
    text = (statement or "").strip()
    if accepted_text_version:
        if accepted_text_version != CONSENT_STATEMENT_VERSION:
            raise ValueError(MSG_VERSION_MISMATCH)
        resolved = ResolvedConsent(CONSENT_STATEMENT_TEXT, CONSENT_STATEMENT_VERSION)
    elif not text:
        raise ValueError(MSG_STATEMENT_NEEDED)
    elif len(text) < CONSENT_STATEMENT_MIN_LEN:
        raise ValueError(MSG_STATEMENT_TOO_SHORT)
    else:
        resolved = ResolvedConsent(text, f"{CONSENT_STATEMENT_VERSION}-custom")
    if not_public_figure_confirmed is not True:
        raise ValueError(MSG_NOT_PUBLIC_FIGURE)
    return resolved


def _snapshot(record: ConsentRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "persona_id": record.persona_id,
        "subject_type": record.subject_type,
        "statement_text": record.statement_text,
        "statement_version": record.statement_version,
        "not_public_figure_confirmed": record.not_public_figure_confirmed,
        "evidence_path": record.evidence_path,
        "recorded_at": record.recorded_at.isoformat(),
        "revoked_at": record.revoked_at.isoformat() if record.revoked_at else None,
    }


def archive_consent(
    session: Session, record: ConsentRecord, persona_name: str, reason: ArchiveReason
) -> ConsentArchive:
    """把授权快照写入不随人物删除的 consent_archive（只 add，不 commit，由调用方提交）。"""
    entry = ConsentArchive(
        persona_id=record.persona_id,
        persona_name=persona_name,
        consent_snapshot=_snapshot(record),
        reason=reason.value,
    )
    session.add(entry)
    return entry


def archive_persona_consents(session: Session, persona: Persona) -> int:
    """删除人物前调用：归档该人物全部授权记录，返回归档条数（不 commit）。"""
    records = session.exec(
        select(ConsentRecord).where(ConsentRecord.persona_id == persona.id)
    ).all()
    for record in records:
        archive_consent(session, record, persona.name, ArchiveReason.PERSONA_DELETED)
    return len(records)


def record_consent(
    session: Session,
    persona_id: str,
    subject_type: str,
    statement_text: str | None = None,
    evidence_path: str | None = None,
    *,
    accepted_text_version: str | None = None,
    not_public_figure_confirmed: bool | None = None,
    reconfirm_after_revoke: bool = False,
) -> ConsentRecord:
    """记录一条授权；时间戳由服务端生成，撤销过的人物重新授权需要显式再确认。"""
    resolved = resolve_consent(
        subject_type, statement_text, accepted_text_version, not_public_figure_confirmed
    )
    if session.get(Persona, persona_id) is None:
        raise LookupError("找不到这个人物，无法记录授权。")
    if not reconfirm_after_revoke and _was_revoked_without_active(session, persona_id):
        raise ValueError(MSG_RECONFIRM_NEEDED)
    record = ConsentRecord(
        persona_id=persona_id,
        subject_type=subject_type,
        statement_text=resolved.statement_text,
        statement_version=resolved.statement_version,
        not_public_figure_confirmed=True,
        evidence_path=evidence_path,
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def _was_revoked_without_active(session: Session, persona_id: str) -> bool:
    """曾有授权被撤销、且当前没有有效授权。"""
    if has_active_consent(session, persona_id):
        return False
    revoked = session.exec(
        select(ConsentRecord)
        .where(ConsentRecord.persona_id == persona_id, col(ConsentRecord.revoked_at).is_not(None))
        .limit(1)
    ).first()
    return revoked is not None


def revoke(session: Session, consent_id: str) -> ConsentRecord:
    """撤回授权并归档快照；重复撤回保留第一次的时间，也不重复归档。"""
    record = session.get(ConsentRecord, consent_id)
    if record is None:
        raise LookupError("找不到这条授权记录。")
    if record.revoked_at is None:
        record.revoked_at = utcnow()
        persona = session.get(Persona, record.persona_id)
        session.add(record)
        archive_consent(session, record, persona.name if persona else "", ArchiveReason.REVOKED)
        session.commit()
        session.refresh(record)
    return record


def has_active_consent(session: Session, persona_id: str) -> bool:
    """该人物是否至少有一条未撤回的授权。"""
    stmt = select(ConsentRecord).where(
        ConsentRecord.persona_id == persona_id,
        ConsentRecord.revoked_at == None,  # noqa: E711
    )
    return session.exec(stmt).first() is not None
