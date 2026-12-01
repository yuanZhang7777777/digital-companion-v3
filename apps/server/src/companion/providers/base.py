"""各类 Provider 的协议与公共数据类。实现放在各自子包，通过 registry 注册。"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ProviderRequires:
    """提供方的运行条件，设置向导据此展示。"""

    gpu: bool
    network: bool
    license_note: str = ""


@dataclass
class ProviderHealth:
    ok: bool
    detail: str
    latency_ms: float | None = None


@dataclass
class AsrResult:
    text: str
    language: str = ""
    emotion: str | None = None
    events: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    requires: ProviderRequires


@runtime_checkable
class LLMProvider(Protocol):
    name: str
    requires: ProviderRequires

    async def chat(
        self, messages: list[dict], *, temperature: float = 0.7, max_tokens: int = 800
    ) -> str: ...

    def stream(
        self, messages: list[dict], *, temperature: float = 0.7, max_tokens: int = 800
    ) -> AsyncIterator[str]: ...

    async def health(self) -> ProviderHealth: ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    name: str
    requires: ProviderRequires
    dim: int

    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    async def health(self) -> ProviderHealth: ...


@runtime_checkable
class TTSProvider(Protocol):
    name: str
    requires: ProviderRequires

    async def synthesize(self, text: str, *, voice_id: str | None = None) -> bytes:
        """返回 WAV 字节。"""
        ...

    async def health(self) -> ProviderHealth: ...


@runtime_checkable
class ASRProvider(Protocol):
    name: str
    requires: ProviderRequires

    async def transcribe(self, audio: bytes, *, sample_rate: int = 16000) -> AsrResult: ...

    async def health(self) -> ProviderHealth: ...
