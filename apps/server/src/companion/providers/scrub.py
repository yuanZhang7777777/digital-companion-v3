"""密钥清洗：错误文本、健康检查、日志在输出前统一走这里。

两层防护：1) 精确替换已知密钥；2) 用正则兜底遮蔽常见形态（sk-…、Bearer …），
应对上游回显了另一把密钥的情况。
"""

import logging
import re
import threading
from collections.abc import Iterable

MASK = "***"
# 太短的“密钥”会把正常文本替换得面目全非，也没有保护价值
MIN_SECRET_LEN = 4

_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{4,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-~+/]{8,}=*"),
)

_lock = threading.Lock()
_registered: set[str] = set()


def register_secret(secret: str | None) -> None:
    """登记一把需要在日志里屏蔽的密钥（进程内有效）。"""
    if secret and len(secret.strip()) >= MIN_SECRET_LEN:
        with _lock:
            _registered.add(secret.strip())


def _settings_secrets() -> list[str]:
    try:
        from companion.config import get_settings

        key = get_settings().llm_api_key_value
    except Exception:
        return []
    return [key] if key else []


def known_secrets() -> list[str]:
    """已登记的密钥与当前配置里的密钥，长的在前（避免短串先替换留下尾巴）。"""
    with _lock:
        pool = set(_registered)
    pool.update(_settings_secrets())
    return sorted((s for s in pool if len(s) >= MIN_SECRET_LEN), key=len, reverse=True)


def scrub(text: str, secrets: Iterable[str | None] = ()) -> str:
    """把 text 中出现的密钥替换为 ***；secrets 之外还会遮蔽常见密钥形态。"""
    if not text:
        return text
    out = text
    for secret in sorted({s.strip() for s in secrets if s}, key=len, reverse=True):
        if len(secret) >= MIN_SECRET_LEN:
            out = out.replace(secret, MASK)
    for pattern in _PATTERNS:
        out = pattern.sub(MASK, out)
    return out


def safe_error_detail(
    exc: BaseException,
    secrets: Iterable[str | None] | None = None,
    fallback: str = "调用大模型失败，请到设置页检查模型地址、密钥和模型名称后重试。",
) -> str:
    """把 Provider 抛出的异常转成可回显给前端的中文说明（已清洗）。

    Provider 层已把 SDK 异常转成带中文提示的 RuntimeError；其他异常一律用兜底文案，
    不回显异常原文。secrets 缺省时使用当前配置与已登记的密钥。
    """
    pool = list(secrets) if secrets is not None else []
    pool.extend(known_secrets())
    if isinstance(exc, RuntimeError) and str(exc):
        return scrub(str(exc), pool)
    return fallback


class SecretScrubbingFilter(logging.Filter):
    """日志过滤器：消息与异常堆栈里出现已知密钥时替换为 ***。

    挂在 handler 上才对所有 logger 的记录生效（logger 上的过滤器不作用于子 logger 的记录）。
    """

    def filter(self, record: logging.LogRecord) -> bool:
        secrets = known_secrets()
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        cleaned = scrub(message, secrets)
        if cleaned != message:
            # 只有确实含密钥时才改写；否则保留原 msg/args。
            # uvicorn 访问日志的格式器要求 args 是原来的 5 元组，
            # 置空会让每条访问日志都格式化失败
            record.msg = cleaned
            record.args = ()
        if record.exc_info and record.exc_info[0] is not None:
            # 异常链（__cause__）里的原始上游报错同样会进堆栈，先格式化再清洗
            text = logging.Formatter().formatException(record.exc_info)
            record.exc_text = scrub(text, secrets)
        elif record.exc_text:
            record.exc_text = scrub(record.exc_text, secrets)
        if record.stack_info:
            record.stack_info = scrub(record.stack_info, secrets)
        return True


_installed_factory = False


def install_log_scrubbing() -> None:
    """让进程内所有日志记录在创建时就被清洗（对任意 handler 都生效），幂等。"""
    global _installed_factory
    if _installed_factory:
        return
    previous = logging.getLogRecordFactory()
    scrubber = SecretScrubbingFilter()

    def factory(*args, **kwargs) -> logging.LogRecord:  # noqa: ANN002, ANN003
        record = previous(*args, **kwargs)
        scrubber.filter(record)
        return record

    logging.setLogRecordFactory(factory)
    _installed_factory = True
