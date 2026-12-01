"""数据权利：导出全部数据、清空全部数据（§9.5）。导出内容不含任何密钥。"""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlmodel import SQLModel, delete, select

from companion.api.schemas import DataDeleteIn
from companion.db.models import (
    CloudConsent,
    ConsentArchive,
    ConsentRecord,
    Conversation,
    DeclarationRecord,
    LifeEvent,
    MemoryFact,
    Message,
    Persona,
    PersonaTrait,
    PersonaVersion,
    RelationshipMemory,
    StyleExemplar,
    StyleProfile,
)
from companion.deps import SessionDep

router = APIRouter(prefix="/data", tags=["data"])

DELETE_ALL_PHRASE = "清空全部数据"

# 导出与清空的表；embedding 是内部索引（二进制），不导出。AppSetting 可能含配置，不导出。
_EXPORT_TABLES: tuple[type[SQLModel], ...] = (
    Persona,
    PersonaTrait,
    StyleProfile,
    StyleExemplar,
    LifeEvent,
    RelationshipMemory,
    MemoryFact,
    Conversation,
    Message,
    ConsentRecord,
    ConsentArchive,
    DeclarationRecord,
    CloudConsent,
    PersonaVersion,
)
_SKIP_COLUMNS = {"embedding"}


def _strip(value: Any) -> Any:
    """递归去掉向量索引：人物版本快照等 JSON 列里也会嵌套 embedding。"""
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k not in _SKIP_COLUMNS}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def _row(obj: SQLModel) -> dict[str, Any]:
    # 先在序列化前排除二进制列：mode="json" 会把 bytes 按 UTF-8 解码，向量字节会直接报错
    return _strip(obj.model_dump(mode="json", exclude=_SKIP_COLUMNS))


@router.get("/export")
def export_all(session: SessionDep) -> dict[str, Any]:
    """导出全部人物、经历、对话与授权记录（JSON）。不含 API 密钥与向量索引。"""
    return {
        "format": "digital-companion-export",
        "version": 1,
        "tables": {
            model.__tablename__: [_row(r) for r in session.exec(select(model))]
            for model in _EXPORT_TABLES
        },
    }


@router.delete("")
def delete_all(body: DataDeleteIn, session: SessionDep) -> dict[str, Any]:
    """清空全部数据。必须携带确认短语；授权归档表同样清空（用户行使删除权）。"""
    if body.confirm.strip() != DELETE_ALL_PHRASE:
        raise HTTPException(
            status_code=400,
            detail=f"确认短语不正确。请输入“{DELETE_ALL_PHRASE}”后再提交；此操作不可恢复。",
        )
    counts: dict[str, int] = {}
    # 先删子表再删人物，避免依赖数据库外键的级联行为
    for model in reversed(_EXPORT_TABLES):
        result = session.exec(delete(model))
        counts[model.__tablename__] = result.rowcount or 0
    session.commit()
    return {"ok": True, "deleted": counts}
