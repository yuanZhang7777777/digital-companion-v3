"""测试与离线用 ASR：返回固定占位结果。"""

from companion.config import Settings
from companion.providers.base import AsrResult, ProviderHealth, ProviderRequires


class StubASR:
    name = "stub"
    requires = ProviderRequires(gpu=False, network=False, license_note="仅返回占位文本")

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings

    async def transcribe(self, audio: bytes, *, sample_rate: int = 16000) -> AsrResult:
        return AsrResult(text="（语音识别未启用）", language="zh", emotion=None, events=[])

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, detail="占位识别，未接入真实 ASR", latency_ms=0.0)
