# ruff: noqa: F811
"""人物、授权、性格条目、版本、人生经历接口。"""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from test_api_common import (  # noqa: F401
    ADULT,
    CONSENT,
    MINOR,
    client,
    db,
    llm,
    new_conversation,
    quick_persona,
    undeclared_client,
)

from companion.db.models import ConsentRecord, Conversation, Message, StyleExemplar


def test_quick_create(client: TestClient, db: Session) -> None:
    persona = quick_persona(client)
    assert persona["name"] == "老周"
    assert persona["version"] == 1
    kinds = [t["kind"] for t in persona["traits"]]
    assert kinds.count("behavior") == 3
    assert kinds.count("catchphrase") == 1
    assert persona["consent"]["subject_type"] == "self"
    assert persona["consent"]["revoked_at"] is None

    # 口头禅同时进入例句库，授权已写库
    assert db.exec(select(StyleExemplar).where(StyleExemplar.persona_id == persona["id"])).all()
    assert db.exec(select(ConsentRecord).where(ConsentRecord.persona_id == persona["id"])).all()

    versions = client.get(f"/api/personas/{persona['id']}/versions").json()
    assert [v["version"] for v in versions] == [1]


def test_create_without_consent_is_rejected(client: TestClient) -> None:
    body = {"name": "老周", "relation_to_user": "朋友", "call_user_as": "小明", "tags": []}
    resp = client.post("/api/personas/quick", json=body)
    assert resp.status_code == 400
    assert "授权" in resp.json()["detail"]
    resp = client.post(
        "/api/personas/quick",
        json={**body, "consent": {"subject_type": "self", "statement": "   "}},
    )
    assert resp.status_code == 400
    resp = client.post("/api/personas", json={k: v for k, v in body.items() if k != "tags"})
    assert resp.status_code == 400
    assert client.get("/api/personas").json() == []


def test_create_with_bad_subject_type(client: TestClient) -> None:
    resp = client.post(
        "/api/personas/quick",
        json={
            "name": "a",
            "relation_to_user": "朋友",
            "call_user_as": "b",
            "consent": {"subject_type": "whatever", "statement": "x"},
        },
    )
    assert resp.status_code == 422
    assert "consent.subject_type" in resp.json()["detail"]


def test_full_create_get_patch_delete(client: TestClient, db: Session) -> None:
    resp = client.post(
        "/api/personas",
        json={
            "name": "小林",
            "relation_to_user": "虚构角色",
            "call_user_as": "主人",
            "hometown": "杭州",
            "consent": {
                "subject_type": "living_other",
                "statement": "本人已口头同意并了解用途",
                "not_public_figure_confirmed": True,
            },
        },
    )
    assert resp.status_code == 200
    pid = resp.json()["id"]
    assert client.get(f"/api/personas/{pid}").json()["hometown"] == "杭州"
    assert [p["id"] for p in client.get("/api/personas").json()] == [pid]

    patched = client.patch(f"/api/personas/{pid}", json={"occupation": "教师", "status": "active"})
    assert patched.status_code == 200
    assert patched.json()["occupation"] == "教师"
    assert patched.json()["status"] == "active"
    assert patched.json()["version"] == 2
    assert client.patch(f"/api/personas/{pid}", json={"status": "bad"}).status_code == 422
    assert client.patch(f"/api/personas/{pid}", json={"name": None}).status_code == 400

    cid = new_conversation(client, pid)
    assert client.delete(f"/api/personas/{pid}").json() == {"ok": True}
    assert client.get(f"/api/personas/{pid}").status_code == 404
    assert client.get(f"/api/conversations/{cid}/messages").status_code == 404
    db.expire_all()
    assert db.exec(select(Conversation)).all() == []
    assert db.exec(select(Message)).all() == []
    assert db.exec(select(ConsentRecord)).all() == []


@pytest.mark.parametrize("relation", ["妈妈", "外婆", "老公", "女朋友", "男友", "恋人", "Mom"])
def test_minor_cannot_create_kin_or_partner(client: TestClient, relation: str) -> None:
    client.post("/api/setup/declaration", json=MINOR)
    resp = client.post(
        "/api/personas/quick",
        json={
            "name": "某人",
            "relation_to_user": relation,
            "call_user_as": "宝贝",
            "tags": [],
            "consent": CONSENT,
        },
    )
    assert resp.status_code == 403
    assert "未成年人" in resp.json()["detail"]
    assert client.get("/api/personas").json() == []


def test_minor_can_create_friend_but_not_patch_into_kin(client: TestClient) -> None:
    client.post("/api/setup/declaration", json=MINOR)
    persona = quick_persona(client, relation="朋友")
    resp = client.patch(f"/api/personas/{persona['id']}", json={"relation_to_user": "妈妈"})
    assert resp.status_code == 403
    resp = client.post(
        "/api/personas",
        json={"name": "x", "relation_to_user": "女朋友", "call_user_as": "y", "consent": CONSENT},
    )
    assert resp.status_code == 403


def test_adult_can_create_kin(client: TestClient) -> None:
    client.post("/api/setup/declaration", json={**ADULT, "confirm_downgrade": True})
    assert quick_persona(client, relation="奶奶")["relation_to_user"] == "奶奶"


def test_traits_and_rollback(client: TestClient) -> None:
    persona = quick_persona(client)
    pid = persona["id"]
    trait = client.post(
        f"/api/personas/{pid}/traits", json={"kind": "never_say", "text": "他从不说“加油”"}
    )
    assert trait.status_code == 200
    assert trait.json()["confirmed"] is True
    assert len(client.get(f"/api/personas/{pid}/traits").json()) == 5
    assert (
        client.post(f"/api/personas/{pid}/traits", json={"kind": "nope", "text": "x"}).status_code
        == 422
    )

    versions = client.get(f"/api/personas/{pid}/versions").json()
    assert [v["version"] for v in versions] == [2, 1]

    rolled = client.post(f"/api/personas/{pid}/versions/1/rollback")
    assert rolled.status_code == 200
    assert all(t["kind"] != "never_say" for t in rolled.json()["traits"])
    # 历史保留，回滚本身是新版本
    after = [v["version"] for v in client.get(f"/api/personas/{pid}/versions").json()]
    assert after[0] > 2

    first = rolled.json()["traits"][0]["id"]
    assert client.delete(f"/api/traits/{first}").json() == {"ok": True}
    assert client.delete(f"/api/traits/{first}").status_code == 404


def test_cross_persona_access_is_404(client: TestClient) -> None:
    a = quick_persona(client, name="甲")
    b = quick_persona(client, name="乙")
    client.post(f"/api/personas/{a['id']}/traits", json={"text": "x"})
    # A 有版本 2，B 没有；用 B 的路径回滚 A 的版本号必须 404
    assert client.post(f"/api/personas/{b['id']}/versions/2/rollback").status_code == 404
    assert client.post("/api/personas/missing/versions/1/rollback").status_code == 404

    conv_a = new_conversation(client, a["id"])
    assert client.get(f"/api/personas/{b['id']}/conversations").json() == []
    assert [c["id"] for c in client.get(f"/api/personas/{a['id']}/conversations").json()] == [
        conv_a
    ]

    ev = client.post(f"/api/personas/{a['id']}/life-events", json={"summary": "在上海读书"}).json()
    assert client.get(f"/api/personas/{b['id']}/life-events").json() == []
    assert [e["id"] for e in client.get(f"/api/personas/{a['id']}/life-events").json()] == [
        ev["id"]
    ]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/personas/nope"),
        ("patch", "/api/personas/nope"),
        ("delete", "/api/personas/nope"),
        ("get", "/api/personas/nope/traits"),
        ("get", "/api/personas/nope/life-events"),
        ("get", "/api/personas/nope/consent"),
        ("get", "/api/personas/nope/versions"),
        ("get", "/api/personas/nope/conversations"),
        ("post", "/api/personas/nope/conversations"),
        ("delete", "/api/traits/nope"),
        ("patch", "/api/life-events/nope"),
        ("delete", "/api/life-events/nope"),
        ("post", "/api/life-events/nope/confirm"),
        ("post", "/api/consent/nope/revoke"),
        ("get", "/api/conversations/nope/messages"),
        ("post", "/api/conversations/nope/messages"),
        ("post", "/api/messages/nope/feedback"),
    ],
)
def test_unknown_ids_return_404_with_chinese_detail(
    client: TestClient, method: str, path: str
) -> None:
    body = {
        "post": {"content": "hi", "kind": "wrong_fact"},
        "patch": {"summary": "x", "name": "x"},
    }.get(method)
    resp = client.request(method, path, json=body)
    assert resp.status_code == 404, resp.text
    assert any("一" <= ch <= "鿿" for ch in resp.json()["detail"])


def test_life_events_flow(client: TestClient) -> None:
    pid = quick_persona(client)["id"]
    url = f"/api/personas/{pid}/life-events"
    told = client.post(url, json={"summary": "一九八五年去了上海", "year_from": 1985}).json()
    assert told["confirmed"] is True  # user_told 默认已确认
    late = client.post(url, json={"summary": "后来搬回老家", "year_from": 2001}).json()
    undated = client.post(url, json={"summary": "喜欢下棋", "when_text": "不记得哪年"}).json()
    cand = client.post(
        url,
        json={"summary": "在纺织厂工作", "year_from": 1979, "source_type": "conversation"},
    ).json()
    assert cand["confirmed"] is False

    order = [e["id"] for e in client.get(url).json()]
    assert order == [cand["id"], told["id"], late["id"], undated["id"]]
    assert [e["id"] for e in client.get(url, params={"confirmed": "false"}).json()] == [cand["id"]]

    confirmed = client.post(f"/api/life-events/{cand['id']}/confirm").json()
    assert confirmed["confirmed"] is True

    patched = client.patch(
        f"/api/life-events/{told['id']}", json={"place": "上海", "importance": 5}
    )
    assert patched.json()["place"] == "上海"
    assert patched.json()["importance"] == 5
    assert client.patch(f"/api/life-events/{told['id']}", json={"year_to": 1980}).status_code == 400
    assert client.patch(f"/api/life-events/{told['id']}", json={"importance": 9}).status_code == 422

    assert client.delete(f"/api/life-events/{late['id']}").json() == {"ok": True}
    assert len(client.get(url).json()) == 3
    assert (
        client.post(url, json={"summary": "x", "year_from": 2000, "year_to": 1990}).status_code
        == 400
    )
    assert client.post(url, json={"summary": "  "}).status_code == 422


def test_consent_endpoints(client: TestClient) -> None:
    pid = quick_persona(client)["id"]
    added = client.post(
        f"/api/personas/{pid}/consent",
        json={
            "subject_type": "authorized_representative",
            "statement": "家属已授权并了解用途",
            "not_public_figure_confirmed": True,
        },
    )
    assert added.status_code == 200
    cid = added.json()["id"]
    assert len(client.get(f"/api/personas/{pid}/consent").json()) == 2
    revoked = client.post(f"/api/consent/{cid}/revoke").json()
    assert revoked["revoked_at"] is not None
    bad = client.post(
        f"/api/personas/{pid}/consent", json={"subject_type": "self", "statement": ""}
    )
    assert bad.status_code == 400
