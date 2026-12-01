# ruff: noqa: F811
"""向导接口：状态、硬件、配置（密钥不回显）、Provider 测试、年龄声明。"""

import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient
from test_api_common import ADULT, MINOR, client, llm, undeclared_client  # noqa: F401, F811

SECRET = "sk-super-secret-123456"


def test_status_defaults_to_demo(undeclared_client: TestClient) -> None:
    body = undeclared_client.get("/api/setup/status").json()
    assert body == {"configured": False, "declaration_done": False, "mode": "demo"}


def test_providers_list(client: TestClient) -> None:
    body = client.get("/api/setup/providers").json()
    assert set(body) == {"llm", "tts", "asr", "embedding"}
    names = {p["name"] for p in body["llm"]}
    assert {"echo", "openai_compat"} <= names
    assert {"gpu", "network"} <= set(body["llm"][0]["requires"])


def test_hardware_shape(client: TestClient) -> None:
    body = client.get("/api/setup/hardware").json()
    assert {"gpu", "vram_gb", "cpu_cores", "ram_gb", "recommended_mode"} <= set(body)
    assert body["cpu_cores"] >= 1
    assert body["recommended_mode"] in {"cloud", "local"}
    if body["gpu"] is None:
        assert body["recommended_mode"] == "cloud"


def test_save_config_never_echoes_api_key(client: TestClient, tmp_path: Path, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    resp = client.post(
        "/api/setup/config",
        json={
            "llm_provider": "openai_compat",
            "llm_base_url": "https://api.deepseek.com/v1",
            "llm_api_key": SECRET,
            "llm_model": "deepseek-chat",
        },
    )
    assert resp.status_code == 200
    assert SECRET not in resp.text
    assert resp.json()["llm_api_key"] == "***"

    got = client.get("/api/setup/config")
    assert SECRET not in got.text
    assert got.json()["llm_provider"] == "openai_compat"
    assert got.json()["llm_api_key"] == "***"

    # 落盘到 data_dir/config.json，状态随之变化
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["llm_api_key"] == SECRET
    status = client.get("/api/setup/status").json()
    assert status["configured"] is True
    assert status["mode"] == "cloud"
    assert SECRET not in caplog.text


def test_save_config_mask_keeps_existing_key(client: TestClient, tmp_path: Path) -> None:
    client.post("/api/setup/config", json={"llm_api_key": SECRET})
    client.post("/api/setup/config", json={"llm_api_key": "***", "llm_model": "m2"})
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["llm_api_key"] == SECRET
    assert saved["llm_model"] == "m2"


def test_local_base_url_is_local_mode(client: TestClient) -> None:
    client.post(
        "/api/setup/config",
        json={"llm_provider": "openai_compat", "llm_base_url": "http://localhost:11434/v1"},
    )
    assert client.get("/api/setup/status").json()["mode"] == "local"


def test_save_config_rejects_bad_values_with_chinese_hint(client: TestClient) -> None:
    resp = client.post("/api/setup/config", json={"llm_provider": "nope"})
    assert resp.status_code == 400
    assert "可选" in resp.json()["detail"]
    resp = client.post("/api/setup/config", json={"llm_base_url": "api.deepseek.com"})
    assert resp.status_code == 400
    assert "http" in resp.json()["detail"]


def test_validation_error_does_not_echo_input(client: TestClient) -> None:
    resp = client.post("/api/setup/config", json={"llm_api_key": [SECRET]})
    assert resp.status_code == 422
    assert SECRET not in resp.text
    assert resp.json()["detail"].startswith("请求参数有误")


def test_test_provider_echo_ok(client: TestClient) -> None:
    resp = client.post("/api/setup/test-provider", json={"kind": "llm", "name": "echo"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_test_provider_failure_is_readable_and_hides_key(client: TestClient) -> None:
    resp = client.post(
        "/api/setup/test-provider",
        json={
            "kind": "llm",
            "name": "openai_compat",
            "config": {
                "llm_base_url": "http://127.0.0.1:1/v1",
                "llm_api_key": SECRET,
                "llm_model": "x",
            },
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert body["detail"]
    assert SECRET not in resp.text


def test_test_provider_unknown_name_is_not_a_crash(client: TestClient) -> None:
    resp = client.post("/api/setup/test-provider", json={"kind": "llm", "name": "zzz"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is False
    assert "可用名称" in resp.json()["detail"]
    assert (
        client.post("/api/setup/test-provider", json={"kind": "bogus", "name": "x"}).status_code
        == 400
    )


def test_declaration(undeclared_client: TestClient) -> None:
    c = undeclared_client
    post = lambda body: c.post("/api/setup/declaration", json=body)  # noqa: E731
    assert post({"age_group": "adult", "agreed": False}).status_code == 400
    assert post({"age_group": "kid", "agreed": True}).status_code == 422
    assert c.get("/api/setup/status").json()["declaration_done"] is False

    assert post(ADULT).status_code == 200
    assert c.get("/api/setup/status").json()["declaration_done"] is True

    # 成人 -> 未成年：立即生效，必须填紧急联系人
    resp = post({"age_group": "minor", "agreed": True})
    assert resp.status_code == 400 and "紧急联系人" in resp.json()["detail"]
    resp = post(MINOR)
    assert resp.status_code == 200 and resp.json()["minor_mode"] is True

    # 未成年 -> 成人：没有二次确认就拒绝，状态保持未成年
    resp = post(ADULT)
    assert resp.status_code == 400 and "额外确认" in resp.json()["detail"]
    assert c.get("/api/setup/declaration").json()["minor_mode"] is True
    resp = post({**ADULT, "confirm_downgrade": True})
    assert resp.status_code == 200 and resp.json()["minor_mode"] is False

    # 历史只追加不删除，且降级确认留痕
    history = c.get("/api/setup/declaration/history").json()
    assert [h["age_group"] for h in history] == ["adult", "minor", "adult"]
    assert history[0]["is_downgrade_confirmation"] is True


def test_health_endpoint(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert set(body) == {"llm", "embedding", "tts", "asr"}
    assert body["llm"]["ok"] is True
