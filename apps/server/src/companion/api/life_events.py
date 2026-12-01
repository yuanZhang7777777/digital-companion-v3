"""人生经历（L2）：时间线的增删改与确认。"""

from fastapi import APIRouter, HTTPException
from sqlmodel import Session, select

from companion.api.schemas import LifeEventIn, LifeEventOut, LifeEventUpdate
from companion.db.models import LifeEvent, SourceType
from companion.deps import SessionDep, get_persona_or_404
from companion.persona.honesty import DEMOTED_CONFIDENCE

router = APIRouter(tags=["life-events"])


def _check_years(year_from: int | None, year_to: int | None) -> None:
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(status_code=400, detail="起始年份不能晚于结束年份，请检查时间。")


def _get_event(session: Session, event_id: str) -> LifeEvent:
    event = session.get(LifeEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="找不到这条经历，可能已被删除。")
    return event


@router.get("/personas/{persona_id}/life-events", response_model=list[LifeEventOut])
def list_life_events(
    persona_id: str, session: SessionDep, confirmed: bool | None = None
) -> list[LifeEvent]:
    get_persona_or_404(session, persona_id)
    stmt = select(LifeEvent).where(LifeEvent.persona_id == persona_id)
    if confirmed is not None:
        stmt = stmt.where(LifeEvent.confirmed == confirmed)
    events = list(session.exec(stmt))
    # 时间线排序：有年份的按年份，无年份的排最后
    events.sort(key=lambda e: (e.year_from is None, e.year_from or 0, e.id))
    return events


@router.post("/personas/{persona_id}/life-events", response_model=LifeEventOut)
def create_life_event(persona_id: str, body: LifeEventIn, session: SessionDep) -> LifeEvent:
    get_persona_or_404(session, persona_id)
    _check_years(body.year_from, body.year_to)
    data = body.model_dump(exclude={"confirmed", "source_type"})
    # 显式传 confirmed 优先于按来源的默认推导；只有用户亲口讲述（user_told）才可能直接确认。
    # 其他来源的候选无论怎么传都先入库为未确认，确认入库只走 /confirm。
    is_user_told = body.source_type == SourceType.USER_TOLD
    confirmed = (body.confirmed if body.confirmed is not None else is_user_told) and is_user_told
    event = LifeEvent(
        persona_id=persona_id, source_type=body.source_type.value, confirmed=confirmed, **data
    )
    session.add(event)
    session.commit()
    session.refresh(event)
    return event


@router.patch("/life-events/{event_id}", response_model=LifeEventOut)
def update_life_event(event_id: str, body: LifeEventUpdate, session: SessionDep) -> LifeEvent:
    event = _get_event(session, event_id)
    changes = body.model_dump(exclude_unset=True)
    if "summary" in changes and changes["summary"] is None:
        raise HTTPException(status_code=400, detail="经历概述不能清空。")
    if "people" in changes and changes["people"] is None:
        changes["people"] = []
    if "importance" in changes and changes["importance"] is None:
        changes["importance"] = event.importance
    if "confirmed" in changes and changes["confirmed"] is None:
        del changes["confirmed"]
    if changes.get("confirmed") is False:
        # 取消确认：同步压低置信度，避免任何按置信度的回退把它当事实
        changes["confidence"] = min(event.confidence, DEMOTED_CONFIDENCE)
    elif changes.get("confirmed") is True:
        event.rejected = False  # 用户重新确认，等于撤销之前的“记错了”
    _check_years(changes.get("year_from", event.year_from), changes.get("year_to", event.year_to))
    for key, value in changes.items():
        setattr(event, key, value)
    # 内容变了就清掉嵌入，下次检索时重新计算
    if changes.keys() & {"summary", "when_text", "place", "people"}:
        event.embedding = None
    session.add(event)
    session.commit()
    session.refresh(event)
    return event


@router.delete("/life-events/{event_id}")
def delete_life_event(event_id: str, session: SessionDep) -> dict:
    session.delete(_get_event(session, event_id))
    session.commit()
    return {"ok": True}


@router.post("/life-events/{event_id}/confirm", response_model=LifeEventOut)
def confirm_life_event(event_id: str, session: SessionDep) -> LifeEvent:
    event = _get_event(session, event_id)
    event.confirmed = True
    event.rejected = False
    session.add(event)
    session.commit()
    session.refresh(event)
    return event
