"""FastAPI 应用入口：uvicorn companion.main:app。"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from companion.api import api_router
from companion.config import get_settings
from companion.db.engine import init_db
from companion.persona.builder import PersonaNotFoundError, VersionNotFoundError
from companion.providers.scrub import install_log_scrubbing

logger = logging.getLogger(__name__)

# 只接受发往本机的请求；其他 Host（如 DNS 重绑定页面带来的域名）一律 400
BASE_ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# pydantic 错误类型 -> 中文提示模板，{field} 为字段路径
_VALIDATION_MESSAGES = {
    "missing": "缺少必填字段“{field}”",
    "string_too_short": "字段“{field}”不能为空或太短",
    "string_too_long": "字段“{field}”内容太长",
    "greater_than_equal": "字段“{field}”的值太小",
    "less_than_equal": "字段“{field}”的值太大",
    "enum": "字段“{field}”的取值不在允许范围内",
    "string_pattern_mismatch": "字段“{field}”的取值不在允许范围内",
    "int_parsing": "字段“{field}”需要是整数",
    "bool_parsing": "字段“{field}”需要是 true 或 false",
    "json_invalid": "请求内容不是有效的 JSON",
}


def _validation_detail(exc: RequestValidationError) -> str:
    # 不回显 input，避免把密钥等敏感内容原样返回
    parts: list[str] = []
    for err in exc.errors():
        field = ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path"))
        template = _VALIDATION_MESSAGES.get(err["type"])
        parts.append(
            template.format(field=field) if template else f"字段“{field}”的值不合法：{err['msg']}"
        )
    return "请求参数有误：" + "；".join(parts) if parts else "请求参数有误，请检查后重试。"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    get_settings().data_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    install_log_scrubbing()
    app = FastAPI(title="数字陪伴 v3", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # 后加的在最外层：先校验 Host，再处理 CORS
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[*BASE_ALLOWED_HOSTS, *settings.extra_allowed_hosts],
    )
    app.include_router(api_router)

    @app.exception_handler(HTTPException)
    async def _http_error(_req: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            {"detail": str(exc.detail)}, status_code=exc.status_code, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": _validation_detail(exc)}, status_code=422)

    @app.exception_handler(PersonaNotFoundError)
    @app.exception_handler(VersionNotFoundError)
    async def _not_found(_req: Request, exc: LookupError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(Exception)
    async def _unexpected(_req: Request, exc: Exception) -> JSONResponse:
        logger.error("未处理的异常：%s", type(exc).__name__, exc_info=True)
        return JSONResponse(
            {"detail": "服务器内部出错了，请稍后重试；如反复出现，请查看后端日志。"},
            status_code=500,
        )

    return app


app = create_app()
