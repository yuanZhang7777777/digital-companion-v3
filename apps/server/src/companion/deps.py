"""FastAPI 依赖与按 id 取数据的归属校验。"""

from typing import Annotated

from fastapi import Depends, HTTPException
from sqlmodel import Session

from companion import providers
from companion.compliance import declaration
from companion.config import Settings, get_settings
from companion.db.engine import get_session
from companion.db.models import Conversation, Message, Persona
from companion.providers.base import EmbeddingProvider, LLMProvider
from companion.providers.registry import ProviderNotFoundError
from companion.vectorstore.base import VectorStore
from companion.vectorstore.numpy_store import NumpyVectorStore

# P0 不做账号体系，所有数据归属固定用户
USER_ID = "local"


def get_settings_dep() -> Settings:
    return get_settings()


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


def _provider(kind: str, settings: Settings):
    try:
        return providers.get(kind, None, settings)
    except ProviderNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def get_llm(settings: SettingsDep) -> LLMProvider:
    return _provider("llm", settings)


def get_embedder(settings: SettingsDep) -> EmbeddingProvider:
    return _provider("embedding", settings)


def get_vector_store() -> VectorStore:
    return NumpyVectorStore()


LLMDep = Annotated[LLMProvider, Depends(get_llm)]
EmbedderDep = Annotated[EmbeddingProvider, Depends(get_embedder)]
StoreDep = Annotated[VectorStore, Depends(get_vector_store)]


def get_persona_or_404(session: Session, persona_id: str) -> Persona:
    persona = session.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(
            status_code=404, detail="找不到这个人物，可能已被删除，请返回人物列表重新选择。"
        )
    return persona


def get_conversation_or_404(session: Session, conversation_id: str) -> Conversation:
    conv = session.get(Conversation, conversation_id)
    if conv is None or conv.user_id != USER_ID:
        raise HTTPException(status_code=404, detail="找不到这段对话，请返回人物页重新开始对话。")
    if session.get(Persona, conv.persona_id) is None:
        raise HTTPException(status_code=404, detail="这段对话所属的人物已被删除。")
    return conv


def get_message_or_404(session: Session, message_id: str) -> tuple[Message, Conversation]:
    msg = session.get(Message, message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="找不到这条消息，可能已被删除。")
    return msg, get_conversation_or_404(session, msg.conversation_id)


def is_minor(session: Session) -> bool:
    """用户是否在最新的年龄声明中声明为未成年人（见 compliance.declaration）。"""
    return declaration.is_minor(session)
