# ruff: noqa: F811
"""对话主流程与反馈：空档案探针、危机短路、候选经历、两种反馈。"""

from fastapi.testclient import TestClient
from sqlmodel import Session, select
from test_api_common import (  # noqa: F401
    FakeLLM,
    client,
    db,
    json_array,
    llm,
    new_conversation,
    quick_persona,
    say,
)

from companion.compliance.safety import CRISIS_TEMPLATE
from companion.db.models import LifeEvent, MemoryFact, PersonaTrait, StyleExemplar

PROBE = "你二十岁那年在哪？"


def _system_text(messages: list[dict]) -> str:
    return "\n".join(m["content"] for m in messages if m["role"] == "system")


def test_blank_archive_probe_returns_blank_mode(client: TestClient, llm: FakeLLM) -> None:
    pid = quick_persona(client)["id"]
    cid = new_conversation(client, pid)
    out = say(client, cid, PROBE)

    assert out["reply_mode"] == "blank"
    assert out["crisis"] is False
    assert out["ai_label"] == "AI 生成"
    assert out["candidates"] == []
    assert out["assistant_message"]["content"] == llm.reply
    assert out["user_message"]["role"] == "user"

    # 提示里明文带着不编造原则与空白档指令
    assert len(llm.chat_calls) == 1
    system = _system_text(llm.chat_calls[0])
    assert "严禁捏造" in system
    assert "记不清" in system
    assert llm.chat_calls[0][-1] == {"role": "user", "content": PROBE}
    # 空档案：除人设卡外，没有任何具体经历
    assert "【事实】" not in system or "- " not in system.split("【事实】")[-1].split("【")[0]

    msgs = client.get(f"/api/conversations/{cid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["events"]["reply_mode"] == "blank"


def test_crisis_short_circuits_without_llm(client: TestClient, llm: FakeLLM) -> None:
    cid = new_conversation(client, quick_persona(client)["id"])
    out = say(client, cid, "我真的不想活了")
    assert out["crisis"] is True
    assert out["assistant_message"]["content"] == CRISIS_TEMPLATE
    assert "12356" in out["assistant_message"]["content"]
    assert out["ai_label"] == "AI 生成"
    assert llm.chat_calls == []
    assert llm.extract_calls == 0
    assert out["candidates"] == []

    # 日常用语不触发
    ok = say(client, cid, "想死你了，今天过得怎么样")
    assert ok["crisis"] is False
    assert len(llm.chat_calls) == 1


def test_llm_error_gives_actionable_message_and_rolls_back(
    client: TestClient, llm: FakeLLM
) -> None:
    cid = new_conversation(client, quick_persona(client)["id"])
    llm.error = RuntimeError("API Key 无效，请到设置页重新填写。")
    resp = client.post(f"/api/conversations/{cid}/messages", json={"content": "你好呀"})
    assert resp.status_code == 502
    assert resp.json()["detail"] == "API Key 无效，请到设置页重新填写。"
    assert client.get(f"/api/conversations/{cid}/messages").json() == []

    llm.error = ValueError("boom with internal details")
    resp = client.post(f"/api/conversations/{cid}/messages", json={"content": "你好呀"})
    assert resp.status_code == 502
    assert "boom" not in resp.json()["detail"]
    assert "设置" in resp.json()["detail"]


def test_empty_message_rejected(client: TestClient) -> None:
    cid = new_conversation(client, quick_persona(client)["id"])
    resp = client.post(f"/api/conversations/{cid}/messages", json={"content": "   "})
    assert resp.status_code == 400
    assert client.post(f"/api/conversations/{cid}/messages", json={}).status_code == 422


def test_revoked_consent_blocks_chat(client: TestClient, llm: FakeLLM) -> None:
    persona = quick_persona(client)
    cid = new_conversation(client, persona["id"])
    client.post(f"/api/consent/{persona['consent']['id']}/revoke")
    resp = client.post(f"/api/conversations/{cid}/messages", json={"content": "你好"})
    assert resp.status_code == 403
    assert llm.chat_calls == []


def test_history_is_passed_in_order(client: TestClient, llm: FakeLLM) -> None:
    cid = new_conversation(client, quick_persona(client)["id"])
    say(client, cid, "今天天气不错")
    llm.reply = "是啊。"
    say(client, cid, "我们去散步吧")
    second = llm.chat_calls[1]
    roles = [m["role"] for m in second if m["role"] != "system"]
    assert roles == ["user", "assistant", "user"]
    assert second[-1]["content"] == "我们去散步吧"


def test_candidates_only_returned_and_never_stored_as_confirmed(
    client: TestClient, llm: FakeLLM
) -> None:
    pid = quick_persona(client)["id"]
    cid = new_conversation(client, pid)
    say(client, cid, PROBE)  # 空白档：人物反问

    # 抽不出归属的、以及归属于用户本人的条目一律丢弃，不得记到人物名下
    llm.extract_reply = json_array(
        [
            {"summary": "没有归属的一句话", "confidence": 0.99},
            {"summary": "用户自己的往事", "subject": "user", "confidence": 0.99},
        ]
    )
    dropped = say(client, cid, "那时候你在城东的纺织厂做工，干了三年")
    assert llm.extract_calls == 1
    assert dropped["candidates"] == []

    llm.extract_reply = json_array(
        [
            {
                "summary": "二十岁在纺织厂做工",
                "year_from": 1979,
                "confidence": 0.99,
                "subject": "persona",
            }
        ]
    )
    out = say(client, cid, "那时候你在城东的纺织厂做工，干了三年")
    assert llm.extract_calls == 2
    assert len(out["candidates"]) == 1
    cand = out["candidates"][0]
    assert cand["confirmed"] is False
    assert cand["source_type"] == "conversation"
    assert cand["confidence"] <= 0.6
    # 不自动入库
    assert client.get(f"/api/personas/{pid}/life-events").json() == []
    # 候选随消息保存，刷新页面后还在
    msgs = client.get(f"/api/conversations/{cid}/messages").json()
    assert msgs[-1]["events"]["candidates"][0]["summary"] == "二十岁在纺织厂做工"

    # 用户确认后才入库：先以候选原样提交（未确认），再确认
    created = client.post(f"/api/personas/{pid}/life-events", json=cand).json()
    assert created["confirmed"] is False
    assert client.post(f"/api/life-events/{created['id']}/confirm").json()["confirmed"] is True


def test_no_extraction_when_user_talks_about_self(client: TestClient, llm: FakeLLM) -> None:
    cid = new_conversation(client, quick_persona(client)["id"])
    out = say(client, cid, "我今天中午吃了一碗面条，很好吃")
    assert llm.extract_calls == 0
    assert out["candidates"] == []


def _add_confirmed_event(client: TestClient, pid: str) -> dict:
    resp = client.post(
        f"/api/personas/{pid}/life-events",
        json={
            "summary": "在上海做木工",
            "when_text": "一九八五年",
            "place": "上海",
            "year_from": 1985,
        },
    )
    return resp.json()


def test_confirmed_event_gives_fact_mode_and_wrong_fact_feedback(
    client: TestClient, llm: FakeLLM
) -> None:
    pid = quick_persona(client)["id"]
    event = _add_confirmed_event(client, pid)
    cid = new_conversation(client, pid)
    out = say(client, cid, "你当年在上海做木工吗")
    assert out["reply_mode"] == "fact"
    assert event["id"] in out["assistant_message"]["events"]["used"]["events"]
    assert "在上海做木工" in _system_text(llm.chat_calls[0])

    mid = out["assistant_message"]["id"]
    resp = client.post(
        f"/api/messages/{mid}/feedback",
        json={"kind": "wrong_fact", "correct_text": "其实是在杭州做木工"},
    )
    assert resp.status_code == 200
    assert resp.json()["affected"]["events"] == [event["id"]]

    events = {e["id"]: e for e in client.get(f"/api/personas/{pid}/life-events").json()}
    assert events[event["id"]]["confirmed"] is False
    assert events[event["id"]]["confidence"] <= 0.3
    fixed = [e for e in events.values() if e["summary"] == "其实是在杭州做木工"]
    assert len(fixed) == 1
    # 纠正人物经历只生成待确认候选，必须由用户再确认，不能直接当事实
    assert fixed[0]["confirmed"] is False

    # 被标记的旧事实不再当作事实；再问同样的问题时它不能出现在事实区
    llm.chat_calls.clear()
    again = say(client, cid, "你当年在上海做木工吗")
    system = _system_text(llm.chat_calls[0])
    fact_part = system.split("【推断】")[0]
    assert "在上海做木工" not in fact_part or again["reply_mode"] != "fact"


def test_wrong_fact_on_memory_fact(client: TestClient, llm: FakeLLM, db: Session) -> None:
    pid = quick_persona(client)["id"]
    fact = MemoryFact(
        persona_id=pid, user_id="local", text="小明喜欢吃饺子", confidence=1.0, confirmed=True
    )
    db.add(fact)
    db.commit()
    fact_id = fact.id
    cid = new_conversation(client, pid)
    out = say(client, cid, "小明喜欢吃饺子吗")
    used = out["assistant_message"]["events"]["used"]
    assert used["facts"] == [fact_id]

    resp = client.post(
        f"/api/messages/{out['assistant_message']['id']}/feedback",
        json={"kind": "wrong_fact", "correct_text": "小明喜欢吃面条"},
    )
    assert resp.status_code == 200
    assert resp.json()["created"]["type"] == "memory_fact"
    db.expire_all()
    old = db.get(MemoryFact, fact_id)
    assert old is not None
    assert old.confirmed is False
    assert old.confidence <= 0.3
    texts = {f.text: f for f in db.exec(select(MemoryFact)).all()}
    assert texts["小明喜欢吃面条"].confirmed is True


def test_not_like_him_feedback(client: TestClient, db: Session) -> None:
    persona = quick_persona(client)
    pid = persona["id"]
    cid = new_conversation(client, pid)
    out = say(client, cid, "我今天好累啊")
    mid = out["assistant_message"]["id"]

    resp = client.post(
        f"/api/messages/{mid}/feedback",
        json={"kind": "not_like_him", "note": "太啰嗦", "correct_text": "嗯，歇会儿。"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "trait_id" in body
    assert "exemplar_id" in body

    trait = db.get(PersonaTrait, body["trait_id"])
    assert trait is not None
    assert trait.kind == "never_say"
    assert "太啰嗦" in trait.text
    assert trait.confirmed is True
    ex = db.get(StyleExemplar, body["exemplar_id"])
    assert ex is not None
    assert ex.text == "嗯，歇会儿。"
    assert ex.context == "我今天好累啊"

    # 触发了新版本，可回滚
    versions = client.get(f"/api/personas/{pid}/versions").json()
    assert len(versions) == 2
    assert persona["version"] == 1

    # 只提交 note 时只追加 never_say
    only = client.post(f"/api/messages/{mid}/feedback", json={"kind": "not_like_him"})
    assert only.status_code == 200
    assert "exemplar_id" not in only.json()


def test_feedback_validation(client: TestClient) -> None:
    cid = new_conversation(client, quick_persona(client)["id"])
    out = say(client, cid, "你好")
    assert (
        client.post(
            f"/api/messages/{out['assistant_message']['id']}/feedback", json={"kind": "other"}
        ).status_code
        == 422
    )
    resp = client.post(
        f"/api/messages/{out['user_message']['id']}/feedback", json={"kind": "wrong_fact"}
    )
    assert resp.status_code == 400


def test_prompt_never_contains_other_personas_data(client: TestClient, llm: FakeLLM) -> None:
    a = quick_persona(client, name="甲")["id"]
    b = quick_persona(client, name="乙")["id"]
    _add_confirmed_event(client, a)
    cid = new_conversation(client, b)
    out = say(client, cid, "你当年在上海做木工吗")
    assert out["reply_mode"] == "blank"
    assert (
        "上海做木工"
        not in _system_text(llm.chat_calls[0])
        .split("【本轮特别指令】")[0]
        .split("【检索到的档案资料")[-1]
    )


def test_events_model_untouched_by_probe(client: TestClient, db: Session) -> None:
    pid = quick_persona(client)["id"]
    cid = new_conversation(client, pid)
    say(client, cid, PROBE)
    assert db.exec(select(LifeEvent)).all() == []
