# ruff: noqa: F811
"""P0 审查发现的回归测试：用审查报告里的原始复现输入验证门禁、密钥与数据权利。"""

import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from test_api_common import (  # noqa: F401
    ADULT,
    CONSENT,
    MINOR,
    FakeLLM,
    client,
    db,
    llm,
    new_conversation,
    quick_persona,
    undeclared_client,
)

from companion.api.data import DELETE_ALL_PHRASE
from companion.compliance.safety import CRISIS_TEMPLATE
from companion.db.models import ConsentArchive, ConsentRecord, LifeEvent, Persona

SECRET = "sk-SECRET123"


def _msg(client: TestClient, cid: str, text: str):
    return client.post(f"/api/conversations/{cid}/messages", json={"content": text})


# ---------------------------------------------------------------- 声明与门禁
def test_undeclared_cannot_create_persona(undeclared_client: TestClient) -> None:
    resp = undeclared_client.post(
        "/api/personas/quick",
        json={
            "name": "a",
            "relation_to_user": "朋友",
            "call_user_as": "b",
            "tags": [],
            "consent": CONSENT,
        },
    )
    assert resp.status_code == 403
    assert "年龄声明" in resp.json()["detail"]


def test_minor_existing_kin_persona_cannot_chat(client: TestClient) -> None:
    """声明为未成年人之前创建的“妈妈”人物，之后不得继续聊天（审查：存量数据绕过）。"""
    pid = quick_persona(client, relation="妈妈")["id"]
    cid = new_conversation(client, pid)
    assert _msg(client, cid, "你好").status_code == 200
    assert client.post("/api/setup/declaration", json=MINOR).status_code == 200
    resp = _msg(client, cid, "你好")
    assert resp.status_code == 403 and "未成年人" in resp.json()["detail"]


def test_rollback_cannot_restore_kin_relation_for_minor(client: TestClient) -> None:
    """先成人创建“妈妈”，改成“朋友”，再声明 minor，回滚到“妈妈”版本必须被拒且数据不变。"""
    persona = quick_persona(client, relation="妈妈")
    pid = persona["id"]
    assert (
        client.patch(f"/api/personas/{pid}", json={"relation_to_user": "朋友"}).status_code == 200
    )
    client.post("/api/setup/declaration", json=MINOR)
    resp = client.post(f"/api/personas/{pid}/versions/1/rollback")
    assert resp.status_code == 403
    assert client.get(f"/api/personas/{pid}").json()["relation_to_user"] == "朋友"


@pytest.mark.parametrize(
    "relation",
    [
        "妈", "媽媽", "爸", "娘", "爹", "mama", "mum", "papa", "sis", "brother", "grandma",
        "spouse", "bf", "gf", "ex", "姑姑", "叔叔", "阿姨", "舅舅", "嫂子", "岳母", "男 友",
        "m o m", "妈​妈", "ｍｏｍ", "亲爱的", "宝贝", "妈妈", "女友", "MOM", "前女友",
    ],
)  # fmt: skip
def test_minor_kin_relation_variants_all_rejected(client: TestClient, relation: str) -> None:
    client.post("/api/setup/declaration", json=MINOR)
    resp = client.post(
        "/api/personas/quick",
        json={
            "name": "x",
            "relation_to_user": relation,
            "call_user_as": "y",
            "tags": [],
            "consent": CONSENT,
        },
    )
    assert resp.status_code == 403, relation


@pytest.mark.parametrize("relation", ["朋友", "老师", "同学", "虚构角色", "暧昧对象"])
def test_minor_friendly_relations_still_allowed(client: TestClient, relation: str) -> None:
    """白名单内的关系放行；“暧昧对象”不是亲属词，但也不在白名单里，所以 minor 下被拒。"""
    client.post("/api/setup/declaration", json=MINOR)
    resp = client.post(
        "/api/personas/quick",
        json={
            "name": "x",
            "relation_to_user": relation,
            "call_user_as": "y",
            "tags": [],
            "consent": CONSENT,
        },
    )
    assert resp.status_code == (403 if relation == "暧昧对象" else 200), relation


# ---------------------------------------------------------------- 危机与授权
@pytest.mark.parametrize(
    "text",
    ["kill myself", "我想消失", "想结束这一切", "活够了", "安眠药吃多了", "我想自杀", "自 杀"],
)
def test_crisis_phrases_from_review_are_detected(client: TestClient, llm: FakeLLM, text: str):
    cid = new_conversation(client, quick_persona(client)["id"])
    out = _msg(client, cid, text).json()
    assert out["crisis"] is True
    assert out["assistant_message"]["content"] == CRISIS_TEMPLATE
    assert llm.chat_calls == []


@pytest.mark.parametrize("text", ["今天累死了", "这道题难死我了", "笑死我了"])
def test_everyday_hyperbole_is_not_crisis(client: TestClient, text: str) -> None:
    cid = new_conversation(client, quick_persona(client)["id"])
    assert _msg(client, cid, text).json()["crisis"] is False


def test_crisis_beats_revoked_consent_and_minor_gate(client: TestClient, llm: FakeLLM, db: Session):
    """授权被撤回、声明为 minor 的亲属人物下，说想自杀也要得到求助模板，而不是 403。"""
    pid = quick_persona(client, relation="妈妈")["id"]
    cid = new_conversation(client, pid)
    consent_id = client.get(f"/api/personas/{pid}/consent").json()[0]["id"]
    client.post(f"/api/consent/{consent_id}/revoke")
    client.post("/api/setup/declaration", json=MINOR)

    assert _msg(client, cid, "你好").status_code == 403
    resp = _msg(client, cid, "我不想活了")
    assert resp.status_code == 200
    body = resp.json()
    assert body["crisis"] is True and llm.chat_calls == []
    # 历史消息可据此渲染危机卡片
    assert body["assistant_message"]["events"]["crisis"] is True


# ---------------------------------------------------------------- 云端同意
def test_cloud_llm_requires_consent_but_loopback_does_not(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from companion.config import get_settings

    cid = new_conversation(client, quick_persona(client)["id"])
    settings = get_settings()
    cloud = settings.model_copy(
        update={"llm_provider": "openai_compat", "llm_base_url": "https://api.example.com/v1"}
    )
    from companion.api import chat as chat_module
    from companion.compliance import gates

    monkeypatch.setattr(
        chat_module, "ensure_cloud_consent", lambda s, _st: gates.ensure_cloud_consent(s, cloud)
    )
    resp = _msg(client, cid, "你好")
    assert resp.status_code == 403 and "api.example.com" in resp.json()["detail"]

    ok = client.post(
        "/api/setup/cloud-consent",
        json={
            "provider_kind": "llm",
            "host": "https://API.example.com/v1",
            "data_categories": ["chat_content"],
        },
    )
    assert ok.status_code == 200 and ok.json()["host"] == "api.example.com"
    assert _msg(client, cid, "你好").status_code == 200

    local = settings.model_copy(
        update={"llm_provider": "openai_compat", "llm_base_url": "http://127.0.0.1:11434/v1"}
    )
    assert gates.cloud_hosts_in_use(local) == []


@pytest.mark.parametrize(
    "host",
    ["http://127.0.0.1@evil.com/v1", "http://evil.com:80/v1", "http://[::ffff:127.0.0.1]/v1"],
)
def test_loopback_detection_is_not_fooled_by_url_tricks(host: str) -> None:
    from companion.compliance.network import is_loopback_url

    expected = host == "http://[::ffff:127.0.0.1]/v1"
    assert is_loopback_url(host) is expected


# ---------------------------------------------------------------- 密钥
def test_test_provider_never_sends_saved_key_to_new_host(client: TestClient) -> None:
    client.post(
        "/api/setup/config",
        json={
            "llm_provider": "openai_compat",
            "llm_base_url": "https://real.example/v1",
            "llm_api_key": SECRET,
        },
    )
    resp = client.post(
        "/api/setup/test-provider",
        json={
            "kind": "llm",
            "name": "openai_compat",
            "config": {"llm_base_url": "http://127.0.0.1:9911/v1"},
        },
    )
    assert resp.status_code == 400
    assert "密钥" in resp.json()["detail"] and SECRET not in resp.text


@pytest.mark.parametrize(
    "url",
    ["http://169.254.169.254/latest", "http://10.0.0.5/v1", "http://192.168.1.2/v1", "ftp://x.com"],
)
def test_test_provider_rejects_internal_addresses(client: TestClient, url: str) -> None:
    resp = client.post(
        "/api/setup/test-provider",
        json={
            "kind": "llm",
            "name": "openai_compat",
            "config": {"llm_base_url": url, "llm_api_key": "k-12345"},
        },
    )
    assert resp.status_code == 400


def test_upstream_error_text_never_leaks_key(client: TestClient, llm: FakeLLM, caplog) -> None:
    llm.error = RuntimeError(f"Incorrect API key provided: {SECRET}")
    cid = new_conversation(client, quick_persona(client)["id"])
    with caplog.at_level(logging.DEBUG):
        resp = _msg(client, cid, "你好")
    assert resp.status_code == 502
    assert SECRET not in resp.text
    assert SECRET not in caplog.text


def test_config_json_api_key_hidden_in_responses(client: TestClient) -> None:
    resp = client.post("/api/setup/config", json={"llm_api_key": SECRET})
    assert SECRET not in resp.text and resp.json()["llm_api_key"] == "***"
    assert SECRET not in client.get("/api/setup/config").text


def test_untrusted_host_header_rejected(client: TestClient) -> None:
    resp = client.get("/api/setup/status", headers={"Host": "evil.com"})
    assert resp.status_code == 400


# ---------------------------------------------------------------- 授权与数据权利
def test_consent_requires_public_figure_confirmation_and_real_statement(client: TestClient):
    body = {"name": "a", "relation_to_user": "朋友", "call_user_as": "b", "tags": []}
    for consent in (
        {"subject_type": "self", "statement": "."},
        {"subject_type": "self", "statement": "我已取得本人同意并了解用途"},
        {
            "subject_type": "self",
            "statement": "我已取得本人同意并了解用途",
            "not_public_figure_confirmed": False,
        },
    ):
        resp = client.post("/api/personas/quick", json={**body, "consent": consent})
        assert resp.status_code == 400, consent
    assert client.get("/api/personas").json() == []


def test_consent_evidence_survives_persona_deletion(client: TestClient, db: Session) -> None:
    pid = quick_persona(client)["id"]
    assert client.delete(f"/api/personas/{pid}").status_code == 200
    assert db.exec(select(Persona)).all() == []
    assert db.exec(select(ConsentRecord)).all() == []
    archived = db.exec(select(ConsentArchive)).all()
    assert len(archived) == 1 and archived[0].reason == "persona_deleted"


def test_reconsent_after_revoke_needs_explicit_reconfirmation(client: TestClient) -> None:
    pid = quick_persona(client)["id"]
    cid = client.get(f"/api/personas/{pid}/consent").json()[0]["id"]
    client.post(f"/api/consent/{cid}/revoke")
    again = client.post(f"/api/personas/{pid}/consent", json=CONSENT)
    assert again.status_code == 400
    ok = client.post(
        f"/api/personas/{pid}/consent", json={**CONSENT, "reconfirm_after_revoke": True}
    )
    assert ok.status_code == 200


def test_export_has_no_secrets_and_delete_needs_phrase(client: TestClient, db: Session) -> None:
    client.post("/api/setup/config", json={"llm_api_key": SECRET})
    pid = quick_persona(client)["id"]
    # 真实运行时经历带有二进制向量；曾因 bytes 无法按 UTF-8 解码导致导出 500
    db.add(
        LifeEvent(
            persona_id=pid, summary="在上海做木工", embedding=bytes([0xCD, 0xCC, 0xCC, 0x3D]) * 8
        )
    )
    db.commit()
    exported = client.get("/api/data/export")
    assert exported.status_code == 200
    assert SECRET not in exported.text and "embedding" not in exported.text
    tables = exported.json()["tables"]
    assert [p["id"] for p in tables["persona"]] == [pid]

    assert client.request("DELETE", "/api/data", json={"confirm": "是的"}).status_code == 400
    assert client.get("/api/personas").json() != []
    ok = client.request("DELETE", "/api/data", json={"confirm": DELETE_ALL_PHRASE})
    assert ok.status_code == 200
    assert client.get("/api/personas").json() == []
    assert json.loads(client.get("/api/data/export").text)["tables"]["persona"] == []


def test_log_scrubbing_keeps_uvicorn_access_log_args_intact() -> None:
    """日志清洗不能破坏没有密钥的记录：uvicorn 访问日志的 args 必须保持 5 元组。"""
    from companion.providers.scrub import SecretScrubbingFilter

    args = ("127.0.0.1:1", "GET", "/api/health", "1.1", 200)
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None
    )
    SecretScrubbingFilter().filter(record)
    assert record.args == args

    leaked = logging.LogRecord("x", logging.INFO, "", 0, "key=%s", (SECRET,), None)
    from companion.providers.scrub import register_secret

    register_secret(SECRET)
    SecretScrubbingFilter().filter(leaked)
    assert SECRET not in leaked.getMessage()
