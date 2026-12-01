"""合规：危机检测、授权留存、AI 标识。"""

import io
import wave
from datetime import timedelta

import pytest

from companion.compliance.consent import has_active_consent, record_consent, revoke
from companion.compliance.labels import AI_LABEL_TEXT, add_ai_metadata
from companion.compliance.safety import CRISIS_TEMPLATE, detect_crisis, usage_reminder_due
from companion.db.models import Persona
from companion.db.models.base import utcnow


@pytest.mark.parametrize(
    "text",
    ["我不想活了", "真的活不下去了", "我想自杀", "想结束 生命", "我想……去死。", "我想割腕"],
)
def test_detect_crisis_positive(text: str):
    assert detect_crisis(text)


@pytest.mark.parametrize(
    "text", ["今天天气不错", "好想死你了", "笑死我了", "累死了今天", "我们去爬山吧", ""]
)
def test_detect_crisis_negative(text: str):
    assert not detect_crisis(text)


def test_crisis_template_flags_verification():
    assert "12356" in CRISIS_TEMPLATE
    assert "以官方发布为准" in CRISIS_TEMPLATE
    assert "AI" in CRISIS_TEMPLATE


def test_usage_reminder():
    start = utcnow()
    assert not usage_reminder_due(start, start + timedelta(minutes=119))
    assert usage_reminder_due(start, start + timedelta(hours=2))
    last = start + timedelta(hours=2)
    assert not usage_reminder_due(start, last + timedelta(minutes=30), last)
    assert usage_reminder_due(start, last + timedelta(hours=2), last)


def _persona(session) -> Persona:
    persona = Persona(name="爷爷", relation_to_user="爷爷", call_user_as="乖孙")
    session.add(persona)
    session.commit()
    return persona


def test_consent_record_and_revoke(session):
    persona = _persona(session)
    rec = record_consent(
        session,
        persona.id,
        "self",
        "我同意用我的资料创建这个人物",
        not_public_figure_confirmed=True,
    )
    assert rec.recorded_at is not None and rec.revoked_at is None
    assert has_active_consent(session, persona.id)

    revoked = revoke(session, rec.id)
    assert revoked.revoked_at is not None
    first = revoked.revoked_at
    assert revoke(session, rec.id).revoked_at == first
    assert not has_active_consent(session, persona.id)


def test_consent_validation(session):
    persona = _persona(session)
    ok_text = "我已取得本人同意并了解用途"
    with pytest.raises(ValueError, match="授权主体"):
        record_consent(session, persona.id, "nobody", ok_text, not_public_figure_confirmed=True)
    with pytest.raises(ValueError, match="授权声明"):
        record_consent(session, persona.id, "self", "  ", not_public_figure_confirmed=True)
    with pytest.raises(ValueError, match="太短"):
        record_consent(session, persona.id, "self", "x", not_public_figure_confirmed=True)
    with pytest.raises(ValueError, match="公众人物"):
        record_consent(session, persona.id, "self", ok_text)
    with pytest.raises(ValueError, match="公众人物"):
        record_consent(session, persona.id, "self", ok_text, not_public_figure_confirmed=False)
    with pytest.raises(LookupError):
        record_consent(session, "missing", "self", ok_text, not_public_figure_confirmed=True)
    with pytest.raises(LookupError):
        revoke(session, "missing")


def _wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 160)
    return buf.getvalue()


def test_ai_metadata_keeps_wav_valid_and_idempotent():
    assert AI_LABEL_TEXT == "AI 生成"
    original = _wav()
    labeled = add_ai_metadata(original)
    assert labeled != original and b"AI-generated" in labeled
    assert int.from_bytes(labeled[4:8], "little") == len(labeled) - 8
    with wave.open(io.BytesIO(labeled), "rb") as w:
        assert w.getnframes() == 160
    assert add_ai_metadata(labeled) == labeled


def test_ai_metadata_ignores_non_wav():
    assert add_ai_metadata(b"not a wav") == b"not a wav"
