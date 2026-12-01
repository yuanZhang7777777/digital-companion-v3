"""OpenAI 兼容的 /embeddings 接口。复用 llm_base_url 与 llm_api_key。"""

import time

import httpx
from openai import AsyncOpenAI

from companion.config import Settings
from companion.providers._openai_errors import check_config, explain_error
from companion.providers.base import ProviderHealth, ProviderRequires

DEFAULT_MODEL = "text-embedding-3-small"


class OpenAICompatEmbedding:
    name = "openai_compat"
    requires = ProviderRequires(
        gpu=False, network=True, license_note="文本会发送给第三方向量服务；指向本地服务则不联网"
    )

    def __init__(
        self,
        settings: Settings,
        *,
        model: str = DEFAULT_MODEL,
        dim: int = 1536,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = settings.llm_base_url.strip()
        self.api_key = settings.llm_api_key_value.strip()
        self.model = model
        # 真实维度以首次返回为准
        self.dim = dim
        self._http_client = http_client
        self._client: AsyncOpenAI | None = None

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = AsyncOpenAI(
                base_url=self.base_url,
                api_key=self.api_key or "EMPTY",
                http_client=self._http_client,
                timeout=60.0,
                max_retries=0,
            )
        return self._client

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        problem = check_config(self.base_url, self.api_key, self.model)
        if problem:
            raise RuntimeError(problem)
        try:
            resp = await self._get_client().embeddings.create(model=self.model, input=texts)
        except Exception as exc:
            raise RuntimeError(
                explain_error(exc, self.base_url, self.model, [self.api_key])
            ) from exc
        vectors = [list(item.embedding) for item in sorted(resp.data, key=lambda d: d.index)]
        if vectors:
            self.dim = len(vectors[0])
        return vectors

    async def health(self) -> ProviderHealth:
        problem = check_config(self.base_url, self.api_key, self.model)
        if problem:
            return ProviderHealth(ok=False, detail=problem)
        start = time.perf_counter()
        try:
            await self.embed(["ping"])
        except RuntimeError as exc:
            return ProviderHealth(ok=False, detail=str(exc))
        latency = (time.perf_counter() - start) * 1000
        return ProviderHealth(ok=True, detail=f"连接正常，向量维度 {self.dim}", latency_ms=latency)
