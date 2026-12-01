"""Provider 注册表：按 (kind, name) 注册工厂，按配置名取实例。"""

from collections.abc import Callable
from typing import Any

from companion.config import Settings

from .base import ProviderInfo, ProviderRequires

KINDS = ("llm", "embedding", "tts", "asr")

# Settings 中保存各 kind 当前所选名称的字段
_SETTING_FIELDS = {
    "llm": "llm_provider",
    "embedding": "embedding_provider",
    "tts": "tts_provider",
    "asr": "asr_provider",
}

Factory = Callable[[Settings], Any]

_factories: dict[str, dict[str, Factory]] = {kind: {} for kind in KINDS}
_requires: dict[str, dict[str, ProviderRequires]] = {kind: {} for kind in KINDS}


class ProviderNotFoundError(ValueError):
    """请求了未注册的 Provider 名称。"""


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        raise ProviderNotFoundError(f"未知的 Provider 类型 '{kind}'，可用类型：{', '.join(KINDS)}")


def register(
    kind: str, name: str, factory: Factory, *, requires: ProviderRequires | None = None
) -> None:
    """注册工厂 factory(settings) -> 实例。

    requires 缺省时读取 factory 上的 requires 属性（工厂是类时即类属性）。
    """
    _check_kind(kind)
    _factories[kind][name] = factory
    resolved = requires or getattr(factory, "requires", None)
    _requires[kind][name] = (
        resolved if isinstance(resolved, ProviderRequires) else ProviderRequires(False, False)
    )


def get(kind: str, name: str | None, settings: Settings) -> Any:
    """取 Provider 实例。name 为 None 时使用 settings 中配置的名称。"""
    _check_kind(kind)
    chosen = name or getattr(settings, _SETTING_FIELDS[kind])
    factories = _factories[kind]
    if chosen not in factories:
        available = "、".join(sorted(factories)) or "（暂无）"
        raise ProviderNotFoundError(
            f"未找到 {kind} 提供方 '{chosen}'，可用名称：{available}。请在设置向导中重新选择。"
        )
    return factories[chosen](settings)


def list_providers(kind: str) -> list[ProviderInfo]:
    _check_kind(kind)
    return [ProviderInfo(name, _requires[kind][name]) for name in sorted(_factories[kind])]
