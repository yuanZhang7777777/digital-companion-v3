"""openai SDK 异常到可操作中文提示的映射，LLM 与 Embedding 共用。"""

from collections.abc import Iterable
from urllib.parse import urlparse

import openai

from companion.compliance.network import is_loopback_url
from companion.providers.scrub import scrub


def is_local_url(base_url: str) -> bool:
    """是否为本机回环地址（本地 Ollama 等，允许不填 Key）。"""
    return is_loopback_url(base_url)


def check_config(base_url: str, api_key: str, model: str) -> str | None:
    """配置缺项时返回提示，齐全返回 None。本地地址（如 Ollama）允许不填 Key。"""
    if not base_url:
        return "未填写接口地址（Base URL），例如 https://api.deepseek.com/v1。"
    if not api_key and not is_local_url(base_url):
        return "未填写 API Key。请到服务商控制台创建 Key 后填入设置向导。"
    if not model:
        return "未填写模型名称。请按服务商文档填写，例如 deepseek-chat。"
    return None


def explain_error(
    exc: Exception, base_url: str, model: str, secrets: Iterable[str | None] = ()
) -> str:
    """把 SDK 异常转成用户能照着处理的中文说明；输出前统一清洗 secrets 与常见密钥形态。"""
    return scrub(_explain(exc, base_url, model), secrets)


def _explain(exc: Exception, base_url: str, model: str) -> str:
    if isinstance(exc, openai.AuthenticationError):
        return "认证失败（401）：API Key 无效或已过期，请检查 Key 是否复制完整。"
    if isinstance(exc, openai.PermissionDeniedError):
        return "无权限（403）：该 Key 无权使用此模型或接口，请检查账户状态与模型权限。"
    if isinstance(exc, openai.NotFoundError):
        return (
            f"未找到模型或接口（404）：请检查模型名 '{model}' 是否正确，"
            f"以及接口地址 '{base_url}' 是否应以 /v1 结尾。"
        )
    if isinstance(exc, openai.RateLimitError):
        return "请求被限流或额度不足（429）：请稍后重试，或检查账户余额。"
    if isinstance(exc, openai.BadRequestError):
        return f"请求被拒绝（400）：请检查模型名 '{model}' 是否正确。服务端信息：{exc.message}"
    if isinstance(exc, openai.APITimeoutError):
        return f"连接超时：{base_url} 响应过慢，请检查网络或稍后重试。"
    if isinstance(exc, openai.APIConnectionError):
        host = urlparse(base_url).hostname or base_url
        return f"无法连接到 {host}：请检查接口地址拼写、网络或代理；本地服务请确认已启动。"
    if isinstance(exc, openai.APIStatusError):
        return f"服务端返回错误（{exc.status_code}）：{exc.message}"
    return f"调用失败：{type(exc).__name__}: {exc}"
