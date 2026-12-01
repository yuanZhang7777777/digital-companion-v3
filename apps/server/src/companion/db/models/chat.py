"""对话记录。"""

from datetime import datetime

from sqlalchemy import JSON, Column, Index, Text
from sqlmodel import Field, SQLModel

from .base import MessageRole, fk_field, new_id, utcnow


class Conversation(SQLModel, table=True):
    __tablename__ = "conversation"

    id: str = Field(default_factory=new_id, primary_key=True)
    persona_id: str = fk_field("persona.id")
    user_id: str = "local"
    title: str | None = None
    summary: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    __tablename__ = "message"
    __table_args__ = (Index("ix_message_conv_created", "conversation_id", "created_at"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    conversation_id: str = fk_field("conversation.id", index=False)
    role: str = MessageRole.USER.value
    content: str = Field(sa_column=Column(Text, nullable=False))
    emotion: str | None = None
    # 附加信息，如 reply_mode、引用的事件 id、候选经历等
    events: dict | list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
