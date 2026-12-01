"""授权留存：固定文案、记录、查看、撤回。"""

from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from companion.api.schemas import ConsentIn, ConsentOut, ConsentStatementOut
from companion.compliance import consent as consent_service
from companion.compliance.gates import ensure_declared
from companion.db.models import ConsentRecord
from companion.deps import SessionDep, get_persona_or_404

router = APIRouter(tags=["consent"])


@router.get("/consent/statement", response_model=ConsentStatementOut)
def consent_statement() -> ConsentStatementOut:
    """服务端固定的授权文案与版本号，前端原样展示给用户勾选。"""
    return ConsentStatementOut(
        version=consent_service.CONSENT_STATEMENT_VERSION,
        text=consent_service.CONSENT_STATEMENT_TEXT,
        min_custom_length=consent_service.CONSENT_STATEMENT_MIN_LEN,
    )


@router.post("/personas/{persona_id}/consent", response_model=ConsentOut)
def add_consent(persona_id: str, body: ConsentIn, session: SessionDep) -> ConsentRecord:
    ensure_declared(session)
    get_persona_or_404(session, persona_id)
    try:
        return consent_service.record_consent(
            session,
            persona_id,
            body.subject_type.value,
            body.text,
            accepted_text_version=body.accepted_text_version,
            not_public_figure_confirmed=body.not_public_figure_confirmed,
            reconfirm_after_revoke=body.reconfirm_after_revoke,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/personas/{persona_id}/consent", response_model=list[ConsentOut])
def list_consent(persona_id: str, session: SessionDep) -> list[ConsentRecord]:
    get_persona_or_404(session, persona_id)
    return list(
        session.exec(
            select(ConsentRecord)
            .where(ConsentRecord.persona_id == persona_id)
            .order_by(col(ConsentRecord.recorded_at).desc())
        )
    )


@router.post("/consent/{consent_id}/revoke", response_model=ConsentOut)
def revoke_consent(consent_id: str, session: SessionDep) -> ConsentRecord:
    # 撤回属于用户权利，不要求声明在先，也不受其他门禁限制
    try:
        return consent_service.revoke(session, consent_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
