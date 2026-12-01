"""OpenAI 兼容接口的 LLM（DeepSeek、GLM、通义、Ollama 等）。"""

import time
from collections.abc import AsyncIterator

import httpx
from openai import AsyncOpenAI

from companion.config import Settings
from companion.providers._openai_errors import check_config, explain_error, is_local_url
from companion.providers.base import ProviderHealth, ProviderRequires


class OpenAICompatLLM:
    name = "openai_compat"
    requires = ProviderRequires(
        gpu=False,
        network=True,
        license_note="调用第三方云服务时对话内容会发送给服务商；指向本地 Ollama 则不联网",
    )

    def __init__(self, settings: Settings, *, http_client: httpx.AsyncClient | None = None) -> None:
        self.base_url = settings.llm_base_url.strip()
        self.api_key = settings.llm_api_key_value.strip()
        self.model = settings.llm_model.strip()
        self._http_client = http_client
        self._client: AsyncOpenAI | None = None

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            # 本地服务无需 Key，但 SDK 要求非空
            self._client = AsyncOpenAI(
                base_url=self.base_url,
                api_key=self.api_key or "EMPTY",
                http_client=self._http_client,
                timeout=60.0,
                max_retries=0,
            )
        return self._client

    def _precheck(self) -> None:
        problem = check_config(self.base_url, self.api_key, self.model)
        if problem:
            raise RuntimeError(problem)

    async def chat(
        self, messages: list[dict], *, temperature: float = 0.7, max_tokens: int = 800
    ) -> str:
        self._precheck()
        try:
            resp = await self._get_client().chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as exc:
            raise RuntimeError(
                explain_error(exc, self.base_url, self.model, [self.api_key])
            ) from exc
        return resp.choices[0].message.content or ""

    async def stream(
        self, messages: list[dict], *, temperature: float = 0.7, max_tokens: int = 800
    ) -> AsyncIterator[str]:
        self._precheck()
        try:
            resp = await self._get_client().chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            async for chunk in resp:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as exc:
            raise RuntimeError(
                explain_error(exc, self.base_url, self.model, [self.api_key])
            ) from exc

    async def health(self) -> ProviderHealth:
        problem = check_config(self.base_url, self.api_key, self.model)
        if problem:
            return ProviderHealth(ok=False, detail=problem)
        start = time.perf_counter()
        try:
            await self._get_client().chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=1,
            )
        except Exception as exc:
            return ProviderHealth(
                ok=False, detail=explain_error(exc, self.base_url, self.model, [self.api_key])
            )
        latency = (time.perf_counter() - start) * 1000
        note = "（本地服务）" if is_local_url(self.base_url) else ""
        return ProviderHealth(
            ok=True, detail=f"连接正常{note}，模型 {self.model}", latency_ms=latency
        )
