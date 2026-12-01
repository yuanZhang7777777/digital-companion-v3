"""REST 路由聚合，统一挂在 /api 前缀下。"""

from fastapi import APIRouter

from companion.api import chat, consent, data, health, life_events, personas, setup

api_router = APIRouter(prefix="/api")
for _module in (health, setup, personas, life_events, consent, chat, data):
    api_router.include_router(_module.router)

__all__ = ["api_router"]
