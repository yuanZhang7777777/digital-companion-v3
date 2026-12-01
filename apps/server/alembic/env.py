"""Alembic 环境：直接使用 companion 的引擎与模型元数据。"""

from sqlmodel import SQLModel

import companion.db.models  # noqa: F401  确保所有表注册到 metadata
from alembic import context
from companion.db.engine import get_engine

target_metadata = SQLModel.metadata


def run_migrations_offline() -> None:
    url = str(get_engine().url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with get_engine().connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,  # SQLite 改表需要批处理模式
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
