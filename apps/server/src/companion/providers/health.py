"""并发检查当前配置下所有 Provider 的健康状态。"""

import asyncio
import dataclasses
import time
from typing import Any

from companion.config import Settings

from . import registry
from .scrub import scrub

CHECK_TIMEOUT = 20.0


async def _check_one(kind: str, settings: Settings) -> tuple[str, dict[str, Any]]:
    name = getattr(settings, f"{kind}_provider")
    requires: dict[str, Any] = {}
    start = time.perf_counter()
    latency: float | None = None
    try:
        provider = registry.get(kind, None, settings)
        name = provider.name
        requires = dataclasses.asdict(provider.requires)
        health = await asyncio.wait_for(provider.health(), CHECK_TIMEOUT)
        ok, detail, latency = health.ok, health.detail, health.latency_ms
    except TimeoutError:
        ok = False
        detail = f"检查超时（{CHECK_TIMEOUT:.0f} 秒），请检查网络或服务是否启动。"
    except Exception as exc:
        ok, detail = False, str(exc) or type(exc).__name__
    # 上游报错可能回显密钥，统一清洗后再对外
    detail = scrub(detail, [settings.llm_api_key_value])
    if latency is None and not ok:
        latency = (time.perf_counter() - start) * 1000
    return kind, {
        "name": name,
        "ok": ok,
        "detail": detail,
        "latency_ms": latency,
        "requires": requires,
    }


async def check_all(settings: Settings) -> dict[str, dict[str, Any]]:
    """返回 {kind: {name, ok, detail, latency_ms, requires}}，单项异常不影响其他项。"""
    results = await asyncio.gather(*(_check_one(kind, settings) for kind in registry.KINDS))
    return dict(results)
