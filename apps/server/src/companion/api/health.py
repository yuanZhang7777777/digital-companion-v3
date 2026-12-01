"""Provider 健康检查。"""

from typing import Any

from fastapi import APIRouter

from companion.deps import SettingsDep
from companion.providers.health import check_all

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(settings: SettingsDep) -> dict[str, Any]:
    return await check_all(settings)
