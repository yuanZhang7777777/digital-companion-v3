"""Provider 抽象与注册表。内置实现由各子包在此处导入以自动注册。"""

from .asr.stub import StubASR
from .base import (
    ASRProvider,
    AsrResult,
    EmbeddingProvider,
    LLMProvider,
    ProviderHealth,
    ProviderInfo,
    ProviderRequires,
    TTSProvider,
)
from .embedding.hash import HashEmbedding
from .embedding.openai_compat import OpenAICompatEmbedding
from .llm.echo import EchoLLM
from .llm.openai_compat import OpenAICompatLLM
from .registry import ProviderNotFoundError, get, list_providers, register
from .tts.stub import StubTTS

register("llm", "echo", EchoLLM)
register("llm", "openai_compat", OpenAICompatLLM)
register("embedding", "hash", HashEmbedding)
register("embedding", "openai_compat", OpenAICompatEmbedding)
register("tts", "stub", StubTTS)
register("asr", "stub", StubASR)

__all__ = [
    "ASRProvider",
    "AsrResult",
    "EmbeddingProvider",
    "LLMProvider",
    "ProviderHealth",
    "ProviderInfo",
    "ProviderNotFoundError",
    "ProviderRequires",
    "TTSProvider",
    "get",
    "list_providers",
    "register",
]
