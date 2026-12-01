"""离线演示用 LLM：不联网，返回固定模板回复，用于无 Key 体验与测试。"""

import asyncio
from collections.abc import AsyncIterator

from companion.config import Settings
from companion.providers.base import ProviderHealth, ProviderRequires


class EchoLLM:
    name = "echo"
    requires = ProviderRequires(gpu=False, network=False, license_note="仅演示，不是真实模型")

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings

    @staticmethod
    def _reply(messages: list[dict]) -> str:
        last = next(
            (str(m.get("content", "")) for m in reversed(messages) if m.get("role") == "user"),
            "",
        ).strip()
        if not last:
            return "（演示模式）我在听，你说吧。"
        return f"（演示模式）你说“{last[:50]}”，我听到了。要体验真实对话，请在设置里配置大模型。"

    async def chat(
        self, messages: list[dict], *, temperature: float = 0.7, max_tokens: int = 800
    ) -> str:
        return self._reply(messages)[:max_tokens]

    async def stream(
        self, messages: list[dict], *, temperature: float = 0.7, max_tokens: int = 800
    ) -> AsyncIterator[str]:
        for ch in await self.chat(messages, temperature=temperature, max_tokens=max_tokens):
            yield ch
            await asyncio.sleep(0)

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True, detail="演示模式，无需联网", latency_ms=0.0)
