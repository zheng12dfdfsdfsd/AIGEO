"""API Token 鉴权与入站滑动窗口限流（进程内，可按配置关闭）。"""

from __future__ import annotations

import hmac
import math
import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.config import Settings

_EXEMPT_PATHS = {"/docs", "/redoc", "/openapi.json", "/api/v1/health"}
_EXEMPT_PREFIXES = ("/api/v1/health/",)
_MAX_TRACKED_CLIENTS = 2048


class SlidingWindowLimiter:
    """按客户端维护时间窗口内的请求时间戳，超出上限即拒绝。"""

    def __init__(self, limit: int, window_seconds: float) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self._window
        if len(self._hits) > _MAX_TRACKED_CLIENTS:
            self._prune(cutoff)
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= self._limit:
            retry_after = max(1, math.ceil(hits[0] + self._window - now))
            return False, retry_after
        hits.append(now)
        return True, 0

    def _prune(self, cutoff: float) -> None:
        for key in [key for key, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
            self._hits.pop(key, None)


def _is_exempt(path: str) -> bool:
    return path in _EXEMPT_PATHS or path.startswith(_EXEMPT_PREFIXES)


def _extract_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    return request.headers.get("x-api-token", "").strip()


class ApiSecurityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, settings: Settings) -> None:
        super().__init__(app)
        self._settings = settings
        self._limiter = (
            SlidingWindowLimiter(settings.rate_limit_requests, settings.rate_limit_window_seconds)
            if settings.rate_limit_enabled
            else None
        )

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        # 预检请求与健康探针不参与鉴权/限流，避免探针被误杀
        if request.method == "OPTIONS" or _is_exempt(request.url.path):
            return await call_next(request)

        if self._limiter is not None:
            client = request.client.host if request.client else "unknown"
            allowed, retry_after = self._limiter.allow(client)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": {
                            "code": "RATE_LIMITED",
                            "message": "请求过于频繁，请稍后重试",
                        }
                    },
                    headers={"Retry-After": str(retry_after)},
                )

        if self._settings.auth_enabled and not self._authorized(request):
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "UNAUTHORIZED",
                        "message": "缺少或无效的 API Token",
                    }
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)

    def _authorized(self, request: Request) -> bool:
        token = _extract_token(request)
        return bool(token) and any(
            hmac.compare_digest(token, candidate) for candidate in self._settings.api_token_list
        )
