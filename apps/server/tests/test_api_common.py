"""API 测试的公共夹具与辅助函数（本文件不含测试）。"""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from companion.db.engine import get_engine, get_session
from companion.deps import get_llm
from companion.main import create_app
from companion.providers.base import ProviderHealth, ProviderRequires

CONSENT = {
    "subject_type": "self",
    "statement": "我已取得本人同意并了解用途",
    "not_public_figure_confirmed": True,
}
ADULT = {"age_group": "adult", "agreed": True}
MINOR = {"age_group": "minor", "agreed": True, "emergency_contact": "张女士 13800000000"}


class FakeLLM:
    """记录调用的假 LLM；抽取经历的调用与普通对话分开计数。"""

    name = "fake"
    requires = ProviderRequires(gpu=False, network=False)

    def __init__(self) -> None:
        self.chat_calls: list[list[dict]] = []
        self.extract_calls = 0
        self.reply = "嗯，我在听。"
        self.extract_reply = "[]"
        self.error: Exception | None = None

    async def chat(self, messages: list[dict], *, temperature: float = 0.7, max_tokens: int = 800):
        if "信息抽取器" in messages[0]["content"]:
            self.extract_calls += 1
            return self.extract_reply
        self.chat_calls.append(messages)
        if self.error is not None:
            raise self.error
        return self.reply

    async def stream(self, messages: list[dict], **kw: Any):
        yield self.reply

    async def health(self) -> ProviderHealth:
        return ProviderHealth(True, "ok", 1.0)


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


def _make_client(app_session_override, llm: FakeLLM) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_session] = app_session_override
    app.dependency_overrides[get_llm] = lambda: llm
    # 服务只接受发往本机的 Host，测试客户端默认的 testserver 会被拒绝
    with TestClient(app, base_url="http://localhost") as c:
        yield c


@pytest.fixture
def undeclared_client(app_session_override, llm: FakeLLM) -> Iterator[TestClient]:
    """尚未做年龄声明的客户端：用来验证“未声明时写接口被拒”。"""
    yield from _make_client(app_session_override, llm)


@pytest.fixture
def client(app_session_override, llm: FakeLLM) -> Iterator[TestClient]:
    """已声明为成人的客户端（绝大多数用例的默认前提）。"""
    for c in _make_client(app_session_override, llm):
        resp = c.post("/api/setup/declaration", json=ADULT)
        assert resp.status_code == 200, resp.text
        yield c


@pytest.fixture
def db() -> Iterator[Session]:
    """直连测试库，用于构造/检查 API 之外的数据（需在 client 之后使用）。"""
    with Session(get_engine()) as s:
        yield s


def quick_persona(client: TestClient, relation: str = "朋友", name: str = "老周") -> dict:
    resp = client.post(
        "/api/personas/quick",
        json={
            "name": name,
            "relation_to_user": relation,
            "call_user_as": "小明",
            "tags": ["温和", "话少", "爱喝茶"],
            "catchphrase": "慢慢来，不着急。",
            "consent": CONSENT,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def new_conversation(client: TestClient, persona_id: str) -> str:
    resp = client.post(f"/api/personas/{persona_id}/conversations")
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def say(client: TestClient, conversation_id: str, text: str) -> dict:
    resp = client.post(f"/api/conversations/{conversation_id}/messages", json={"content": text})
    assert resp.status_code == 200, resp.text
    return resp.json()


def json_array(items: list[dict]) -> str:
    return json.dumps(items, ensure_ascii=False)
