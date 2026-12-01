"""测试与离线用 TTS：生成静音 WAV，时长按文本长度估算。"""

import io
import wave

from companion.config import Settings
from companion.providers.base import ProviderHealth, ProviderRequires

SAMPLE_RATE = 16000
SECONDS_PER_CHAR = 0.2
MIN_SECONDS = 0.3
MAX_SECONDS = 30.0


class StubTTS:
    name = "stub"
    requires = ProviderRequires(gpu=False, network=False, license_note="仅输出静音")

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings

    async def synthesize(self, text: str, *, voice_id: str | None = None) -> bytes:
        seconds = min(max(len(text) * SECONDS_PER_CHAR, MIN_SECONDS), MAX_SECONDS)
        frames = int(SAMPLE_RATE * seconds)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(b"\x00\x00" * frames)
        return buf.getvalue()

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, detail="占位语音（静音），未接入真实 TTS", latency_ms=0.0)
