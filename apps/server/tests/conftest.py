"""测试夹具：每个测试用独立的临时 SQLite，并覆盖 get_session。"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlmodel import Session

from companion.config import get_settings
from companion.db.engine import get_engine, init_db, reset_engines


@pytest.fixture
def db_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setenv("COMPANION_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("COMPANION_DATABASE_URL", url)
    get_settings.cache_clear()
    reset_engines()
    yield url
    reset_engines()
    get_settings.cache_clear()


@pytest.fixture
def session(db_url: str) -> Iterator[Session]:
    init_db()
    with Session(get_engine()) as s:
        yield s


@pytest.fixture
def app_session_override(db_url: str):
    """返回 get_session 的覆盖函数，API 测试里用 app.dependency_overrides 挂上。"""
    init_db()

    def _override() -> Iterator[Session]:
        with Session(get_engine()) as s:
            yield s

    return _override
