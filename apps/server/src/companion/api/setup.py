"""首次运行向导：状态、硬件检测、Provider 配置与测试、授权文案、年龄声明、云端处理同意。"""

import asyncio
import ctypes
import dataclasses
import os
import platform
import shutil
import subprocess
import sys
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from pydantic import SecretStr
from sqlmodel import col, select

from companion import providers
from companion.api.schemas import (
    CloudConsentIn,
    CloudConsentOut,
    CloudHostStatus,
    ConsentStatementOut,
    DeclarationHistoryItem,
    DeclarationIn,
    DeclarationOut,
    ProviderTestIn,
    SetupConfigIn,
)
from companion.compliance import consent as consent_service
from companion.compliance import declaration as declaration_service
from companion.compliance.gates import (
    CLOUD_DATA_CATEGORIES,
    cloud_hosts_in_use,
    has_cloud_consent,
)
from companion.compliance.network import extract_host, validate_outbound_base_url
from companion.config import Settings, get_settings, save_user_config
from companion.db.models import CloudConsent, DeclarationRecord
from companion.db.models.base import utcnow
from companion.deps import SessionDep, SettingsDep
from companion.providers.base import ProviderHealth
from companion.providers.registry import KINDS
from companion.providers.scrub import scrub

router = APIRouter(prefix="/setup", tags=["setup"])

MASK = "***"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
# 向导允许写入 config.json 的字段（data_dir 不可经此修改）
CONFIG_FIELDS = (
    "llm_provider",
    "llm_base_url",
    "llm_api_key",
    "llm_model",
    "tts_provider",
    "asr_provider",
    "embedding_provider",
)
LOCAL_MODE_MIN_VRAM_GB = 8.0
HARDWARE_PROBE_TIMEOUT = 5
PROVIDER_TEST_TIMEOUT = 25


def _is_local_url(url: str) -> bool:
    try:
        return (urlparse(url).hostname or "") in LOCAL_HOSTS
    except ValueError:
        return False


def _mode(settings: Settings) -> str:
    if settings.llm_provider == "echo":
        return "demo"
    return "local" if _is_local_url(settings.llm_base_url) else "cloud"


def _masked_config(settings: Settings) -> dict[str, Any]:
    """当前生效的配置；api_key 永远只返回占位符。"""
    data = {name: getattr(settings, name) for name in CONFIG_FIELDS if name != "llm_api_key"}
    data["llm_api_key"] = MASK if settings.llm_api_key_value else ""
    return data


@router.get("/status")
def setup_status(session: SessionDep, settings: SettingsDep) -> dict[str, Any]:
    return {
        # 向导保存过配置（含主动选择演示模式），或已通过环境变量配置了真实模型
        "configured": settings.config_path.is_file() or settings.llm_provider != "echo",
        "declaration_done": declaration_service.is_declared(session),
        "mode": _mode(settings),
    }


# ---------------------------------------------------------------- 硬件
def _ram_gb() -> float | None:
    try:
        if sys.platform == "win32":

            class MemStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MemStatus()
            stat.dwLength = ctypes.sizeof(MemStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))  # type: ignore[attr-defined]
            return round(stat.ullTotalPhys / 1024**3, 1)
        if sys.platform == "darwin":
            out = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True,
                text=True,
                timeout=HARDWARE_PROBE_TIMEOUT,
                check=True,
            )
            return round(int(out.stdout.strip()) / 1024**3, 1)
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024**2, 1)
    except Exception:
        return None
    return None


def _detect_gpu() -> tuple[str | None, float | None]:
    """用 nvidia-smi 找显存最大的显卡；没有驱动或命令失败时返回 (None, None)。"""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None, None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=HARDWARE_PROBE_TIMEOUT,
            check=True,
        )
        best: tuple[str, float] | None = None
        for line in out.stdout.strip().splitlines():
            name, _, mem = line.rpartition(",")
            vram = float(mem.strip()) / 1024
            if best is None or vram > best[1]:
                best = (name.strip(), vram)
    except Exception:
        return None, None
    return (best[0], round(best[1], 1)) if best else (None, None)


@router.get("/hardware")
def hardware() -> dict[str, Any]:
    gpu, vram = _detect_gpu()
    return {
        "gpu": gpu,
        "vram_gb": vram,
        "cpu_cores": os.cpu_count() or 1,
        "ram_gb": _ram_gb(),
        "os": platform.system(),
        "recommended_mode": "local" if vram and vram >= LOCAL_MODE_MIN_VRAM_GB else "cloud",
    }


# ---------------------------------------------------------------- Provider
@router.get("/providers")
def list_all_providers() -> dict[str, list[dict[str, Any]]]:
    return {
        kind: [dataclasses.asdict(info) for info in providers.list_providers(kind)]
        for kind in KINDS
    }


@router.get("/config")
def get_config(settings: SettingsDep) -> dict[str, Any]:
    return _masked_config(settings)


def _validate_updates(updates: dict[str, Any]) -> None:
    for name, value in updates.items():
        kind = name.removesuffix("_provider")
        if name.endswith("_provider") and kind in KINDS:
            known = {info.name for info in providers.list_providers(kind)}
            if value not in known:
                raise HTTPException(
                    status_code=400,
                    detail=f"不支持的 {kind} 提供方“{value}”，可选：{'、'.join(sorted(known))}。",
                )
    base_url = updates.get("llm_base_url")
    if base_url and not base_url.startswith(("http://", "https://")):
        raise HTTPException(
            status_code=400,
            detail="模型服务地址需要以 http:// 或 https:// 开头，例如 https://api.deepseek.com/v1。",
        )


@router.post("/config")
def save_config(body: SetupConfigIn) -> dict[str, Any]:
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    # 前端回传占位符表示“不修改密钥”
    if updates.get("llm_api_key") == MASK:
        del updates["llm_api_key"]
    _validate_updates(updates)
    settings = get_settings()
    if updates:
        save_user_config(updates, settings)
    return _masked_config(get_settings())


@router.post("/test-provider")
async def test_provider(body: ProviderTestIn, settings: SettingsDep) -> dict[str, Any]:
    if body.kind not in KINDS:
        raise HTTPException(
            status_code=400, detail=f"未知的类型“{body.kind}”，可选：{'、'.join(KINDS)}。"
        )
    overrides = {
        k: v for k, v in (body.config or {}).items() if k in CONFIG_FIELDS and v is not None
    }
    new_key = overrides.pop("llm_api_key", None)
    if new_key == MASK:
        new_key = None
    base_url = overrides.get("llm_base_url")
    if base_url:
        # 覆盖地址时绝不沿用已保存的密钥，否则任何调用方都能把真实密钥发往自己指定的主机
        if not new_key and base_url != settings.llm_base_url:
            raise HTTPException(
                status_code=400,
                detail="测试新的模型服务地址时，需要同时填写这个地址对应的密钥；"
                "出于安全考虑，不会把已保存的密钥发送到新地址。",
            )
        try:
            validate_outbound_base_url(base_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    update: dict[str, Any] = dict(overrides)
    if new_key:
        update["llm_api_key"] = SecretStr(new_key)
    trial = settings.model_copy(update=update)
    secrets = [trial.llm_api_key_value]
    try:
        provider = providers.get(body.kind, body.name, trial)
        health = await asyncio.wait_for(provider.health(), PROVIDER_TEST_TIMEOUT)
    except TimeoutError:
        health = ProviderHealth(
            False, f"检查超时（{PROVIDER_TEST_TIMEOUT} 秒），请检查网络或服务地址。"
        )
    except Exception as exc:
        health = ProviderHealth(False, scrub(str(exc) or type(exc).__name__, secrets))
    return {
        "ok": health.ok,
        "detail": scrub(health.detail, secrets),
        "latency_ms": health.latency_ms,
    }


# ---------------------------------------------------------------- 授权文案
@router.get("/consent-text", response_model=ConsentStatementOut)
def consent_text() -> ConsentStatementOut:
    """服务端固定的授权文案与版本号（与 /api/consent/statement 相同，向导使用此路径）。"""
    return ConsentStatementOut(
        version=consent_service.CONSENT_STATEMENT_VERSION,
        text=consent_service.CONSENT_STATEMENT_TEXT,
        min_custom_length=consent_service.CONSENT_STATEMENT_MIN_LEN,
    )


# ---------------------------------------------------------------- 年龄声明
def _declaration_out(current: DeclarationRecord | None) -> DeclarationOut:
    done = current is not None and current.agreed
    return DeclarationOut(
        declaration_done=done,
        age_group=current.age_group if current else None,
        minor_mode=bool(done and current and current.age_group == "minor"),
        emergency_contact=current.emergency_contact if current else None,
        recorded_at=current.created_at if current else None,
    )


@router.get("/declaration", response_model=DeclarationOut)
def get_declaration(session: SessionDep) -> DeclarationOut:
    return _declaration_out(declaration_service.latest_declaration(session))


@router.get("/declaration/history", response_model=list[DeclarationHistoryItem])
def declaration_history(session: SessionDep) -> list[DeclarationRecord]:
    return list(
        session.exec(select(DeclarationRecord).order_by(col(DeclarationRecord.created_at).desc()))
    )


@router.post("/declaration", response_model=DeclarationOut)
def declaration(body: DeclarationIn, session: SessionDep) -> DeclarationOut:
    try:
        record = declaration_service.record_declaration(
            session,
            body.age_group,
            body.agreed,
            emergency_contact=body.emergency_contact,
            confirm_downgrade=body.confirm_downgrade,
        )
    except declaration_service.DeclarationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _declaration_out(record)


# ---------------------------------------------------------------- 云端处理同意
def _normalize_categories(categories: list[str]) -> list[str]:
    unknown = [c for c in categories if c not in CLOUD_DATA_CATEGORIES]
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"不认识的数据类别：{'、'.join(unknown)}。"
            f"可选：{'、'.join(CLOUD_DATA_CATEGORIES)}。",
        )
    return sorted(set(categories))


@router.post("/cloud-consent", response_model=CloudConsentOut)
def add_cloud_consent(body: CloudConsentIn, session: SessionDep) -> CloudConsent:
    host = extract_host(body.host)
    if not host:
        raise HTTPException(
            status_code=400, detail="无法识别服务商域名，请填写形如 api.deepseek.com 的域名。"
        )
    record = CloudConsent(
        provider_kind=body.provider_kind,
        host=host,
        data_categories=_normalize_categories(body.data_categories),
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


@router.get("/cloud-consent", response_model=list[CloudConsentOut])
def list_cloud_consent(session: SessionDep) -> list[CloudConsent]:
    return list(session.exec(select(CloudConsent).order_by(col(CloudConsent.granted_at).desc())))


@router.get("/cloud-consent/status", response_model=list[CloudHostStatus])
def cloud_consent_status(session: SessionDep, settings: SettingsDep) -> list[CloudHostStatus]:
    """当前配置下会外发数据的主机，以及各自是否已同意。"""
    return [
        CloudHostStatus(
            provider_kind=kind, host=host, consented=has_cloud_consent(session, kind, host)
        )
        for kind, host in cloud_hosts_in_use(settings)
    ]


@router.post("/cloud-consent/{consent_id}/revoke", response_model=CloudConsentOut)
def revoke_cloud_consent(consent_id: str, session: SessionDep) -> CloudConsent:
    record = session.get(CloudConsent, consent_id)
    if record is None:
        raise HTTPException(status_code=404, detail="找不到这条云端同意记录。")
    if record.revoked_at is None:
        record.revoked_at = utcnow()
        session.add(record)
        session.commit()
        session.refresh(record)
    return record
