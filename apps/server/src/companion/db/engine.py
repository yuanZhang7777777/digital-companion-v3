"""引擎与会话。测试可用 COMPANION_DATABASE_URL 指向临时 SQLite。"""

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from companion.config import get_settings

_engines: dict[str, Engine] = {}


def _build_engine(url: str) -> Engine:
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite":
        return create_engine(url, pool_pre_ping=True)

    if parsed.database in (None, "", ":memory:"):
        engine = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    else:
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_conn, _record) -> None:  # noqa: ANN001
        # SQLite 默认不强制外键，级联删除依赖它
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def get_engine() -> Engine:
    """按当前配置的数据库地址返回（缓存的）引擎。"""
    url = get_settings().database_url
    if url not in _engines:
        _engines[url] = _build_engine(url)
    return _engines[url]


def reset_engines() -> None:
    """释放所有缓存的引擎，供测试使用。"""
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()


def init_db() -> None:
    """建表（幂等）。生产环境以 Alembic 迁移为准，此函数用于首次运行与测试。"""
    import companion.db.models  # noqa: F401

    SQLModel.metadata.create_all(get_engine())


def get_session() -> Iterator[Session]:
    """FastAPI 依赖：每个请求一个同步 Session。"""
    with Session(get_engine()) as session:
        yield session
