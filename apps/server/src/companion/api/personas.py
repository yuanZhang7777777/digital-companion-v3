"""人物、性格条目与版本管理。"""

from fastapi import APIRouter, HTTPException
from sqlmodel import Session, col, select

from companion.api.schemas import (
    ConsentIn,
    ConsentOut,
    PersonaCreate,
    PersonaDetail,
    PersonaOut,
    PersonaQuickCreate,
    PersonaUpdate,
    TraitIn,
    TraitOut,
    VersionOut,
)
from companion.compliance.consent import archive_persona_consents, record_consent, resolve_consent
from companion.compliance.gates import ensure_declared, ensure_relation_allowed
from companion.db.models import (
    ConsentRecord,
    Persona,
    PersonaTrait,
    PersonaVersion,
    SourceType,
    StyleExemplar,
    TraitKind,
)
from companion.deps import SessionDep, get_persona_or_404
from companion.persona.builder import rollback_persona, snapshot_persona

router = APIRouter(tags=["personas"])


def _require_consent(consent: ConsentIn | None) -> ConsentIn:
    """创建人物前校验授权声明（缺失、文案过短、未确认非公众人物一律 400）。"""
    if consent is None:
        raise HTTPException(
            status_code=400,
            detail="创建人物需要先声明授权：请确认已取得被模拟者本人同意，或已获得有权人的授权。",
        )
    try:
        resolve_consent(
            consent.subject_type.value,
            consent.text,
            consent.accepted_text_version,
            consent.not_public_figure_confirmed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return consent


def _detail(session: Session, persona: Persona) -> PersonaDetail:
    traits = session.exec(
        select(PersonaTrait).where(PersonaTrait.persona_id == persona.id).order_by(PersonaTrait.id)
    ).all()
    consent = session.exec(
        select(ConsentRecord)
        .where(ConsentRecord.persona_id == persona.id)
        .order_by(col(ConsentRecord.recorded_at).desc())
        .limit(1)
    ).first()
    out = PersonaDetail.model_validate(persona)
    out.traits = [TraitOut.model_validate(t) for t in traits]
    out.consent = ConsentOut.model_validate(consent) if consent else None
    return out


def _save_consent(session: Session, persona: Persona, consent: ConsentIn) -> None:
    record_consent(
        session,
        persona.id,
        consent.subject_type.value,
        consent.text,
        accepted_text_version=consent.accepted_text_version,
        not_public_figure_confirmed=consent.not_public_figure_confirmed,
    )


@router.get("/personas", response_model=list[PersonaOut])
def list_personas(session: SessionDep) -> list[Persona]:
    return list(session.exec(select(Persona).order_by(col(Persona.created_at).desc())))


@router.post("/personas", response_model=PersonaDetail)
def create_persona(body: PersonaCreate, session: SessionDep) -> PersonaDetail:
    ensure_declared(session)
    consent = _require_consent(body.consent)
    ensure_relation_allowed(session, body.relation_to_user)
    persona = Persona(**body.model_dump(exclude={"consent"}))
    session.add(persona)
    session.commit()
    session.refresh(persona)
    _save_consent(session, persona, consent)
    snapshot_persona(session, persona.id, "创建人物")
    session.refresh(persona)
    return _detail(session, persona)


@router.post("/personas/quick", response_model=PersonaDetail)
def quick_create_persona(body: PersonaQuickCreate, session: SessionDep) -> PersonaDetail:
    ensure_declared(session)
    consent = _require_consent(body.consent)
    ensure_relation_allowed(session, body.relation_to_user)
    persona = Persona(
        name=body.name, relation_to_user=body.relation_to_user, call_user_as=body.call_user_as
    )
    session.add(persona)
    session.commit()
    session.refresh(persona)

    seen: set[str] = set()
    for tag in body.tags:
        if tag and tag not in seen:
            seen.add(tag)
            session.add(
                PersonaTrait(
                    persona_id=persona.id,
                    kind=TraitKind.BEHAVIOR.value,
                    text=f"性格特点：{tag}",
                )
            )
    if body.catchphrase:
        session.add(
            PersonaTrait(
                persona_id=persona.id, kind=TraitKind.CATCHPHRASE.value, text=body.catchphrase
            )
        )
        # 口头禅同时作为真实例句，嵌入在第一次检索时补算
        session.add(
            StyleExemplar(
                persona_id=persona.id,
                text=body.catchphrase,
                source_type=SourceType.USER_TOLD.value,
            )
        )
    session.commit()
    _save_consent(session, persona, consent)
    snapshot_persona(session, persona.id, "快速创建")
    session.refresh(persona)
    return _detail(session, persona)


@router.get("/personas/{persona_id}", response_model=PersonaDetail)
def get_persona(persona_id: str, session: SessionDep) -> PersonaDetail:
    return _detail(session, get_persona_or_404(session, persona_id))


@router.patch("/personas/{persona_id}", response_model=PersonaDetail)
def update_persona(persona_id: str, body: PersonaUpdate, session: SessionDep) -> PersonaDetail:
    ensure_declared(session)
    persona = get_persona_or_404(session, persona_id)
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "relation_to_user", "call_user_as"):
        if required in changes and changes[required] is None:
            raise HTTPException(status_code=400, detail="名字、关系和对用户的称呼不能清空。")
    if changes.get("relation_to_user"):
        ensure_relation_allowed(session, changes["relation_to_user"])
    if "status" in changes and changes["status"] is not None:
        changes["status"] = changes["status"].value
    for key, value in changes.items():
        setattr(persona, key, value)
    session.add(persona)
    session.commit()
    if changes:
        snapshot_persona(session, persona.id, "编辑人物资料")
    session.refresh(persona)
    return _detail(session, persona)


@router.delete("/personas/{persona_id}")
def delete_persona(persona_id: str, session: SessionDep) -> dict:
    persona = get_persona_or_404(session, persona_id)
    # 授权证据不随人物删除：先把快照写进无外键的 consent_archive，再级联删除子表
    archive_persona_consents(session, persona)
    session.delete(persona)
    session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- 性格条目
@router.get("/personas/{persona_id}/traits", response_model=list[TraitOut])
def list_traits(persona_id: str, session: SessionDep) -> list[PersonaTrait]:
    get_persona_or_404(session, persona_id)
    return list(
        session.exec(
            select(PersonaTrait)
            .where(PersonaTrait.persona_id == persona_id)
            .order_by(PersonaTrait.id)
        )
    )


@router.post("/personas/{persona_id}/traits", response_model=TraitOut)
def add_trait(persona_id: str, body: TraitIn, session: SessionDep) -> PersonaTrait:
    ensure_declared(session)
    get_persona_or_404(session, persona_id)
    trait = PersonaTrait(
        persona_id=persona_id,
        kind=body.kind.value,
        text=body.text,
        source_type=body.source_type.value,
    )
    session.add(trait)
    session.commit()
    session.refresh(trait)
    snapshot_persona(session, persona_id, "新增性格条目")
    return trait


@router.delete("/traits/{trait_id}")
def delete_trait(trait_id: str, session: SessionDep) -> dict:
    ensure_declared(session)
    trait = session.get(PersonaTrait, trait_id)
    if trait is None:
        raise HTTPException(status_code=404, detail="找不到这条性格设定，可能已被删除。")
    persona_id = trait.persona_id
    session.delete(trait)
    session.commit()
    snapshot_persona(session, persona_id, "删除性格条目")
    return {"ok": True}


# ---------------------------------------------------------------- 版本
@router.get("/personas/{persona_id}/versions", response_model=list[VersionOut])
def list_versions(persona_id: str, session: SessionDep) -> list[PersonaVersion]:
    get_persona_or_404(session, persona_id)
    return list(
        session.exec(
            select(PersonaVersion)
            .where(PersonaVersion.persona_id == persona_id)
            .order_by(col(PersonaVersion.version).desc())
        )
    )


@router.post("/personas/{persona_id}/versions/{version}/rollback", response_model=PersonaDetail)
def rollback(persona_id: str, version: int, session: SessionDep) -> PersonaDetail:
    ensure_declared(session)
    get_persona_or_404(session, persona_id)
    target = session.exec(
        select(PersonaVersion).where(
            PersonaVersion.persona_id == persona_id, PersonaVersion.version == version
        )
    ).first()
    if target is not None:
        # 回滚会把快照里的关系写回，未成年人模式下必须重新校验
        ensure_relation_allowed(session, target.snapshot["persona"]["relation_to_user"])
    # PersonaNotFoundError / VersionNotFoundError 由 main 统一转为 404
    persona = rollback_persona(session, persona_id, version)
    return _detail(session, persona)
