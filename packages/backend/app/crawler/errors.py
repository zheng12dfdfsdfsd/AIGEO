"""抓取层异常与错误码。错误码同时写入审计结果，前端按码展示。"""

from __future__ import annotations


class CrawlError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.status_code = status_code


class InvalidUrlError(CrawlError):
    def __init__(self, message: str = "URL 格式不合法，仅支持 http/https 公网地址") -> None:
        super().__init__("INVALID_URL", message, retryable=False)


class BlockedAddressError(CrawlError):
    def __init__(self, message: str = "目标地址指向内网或保留地址，已拒绝抓取") -> None:
        super().__init__("BLOCKED_ADDRESS", message, retryable=False)


class RobotsDeniedError(CrawlError):
    def __init__(self, message: str = "robots.txt 禁止抓取该地址") -> None:
        super().__init__("ROBOTS_DISALLOWED", message, retryable=False)


class FetchTimeoutError(CrawlError):
    def __init__(self, message: str = "抓取超时") -> None:
        super().__init__("FETCH_TIMEOUT", message, retryable=True)


class FetchHttpError(CrawlError):
    def __init__(self, status_code: int, message: str | None = None) -> None:
        retryable = status_code == 429 or status_code >= 500
        super().__init__(
            "FETCH_HTTP_ERROR",
            message or f"目标站点返回 HTTP {status_code}",
            retryable=retryable,
            status_code=status_code,
        )


class UnsupportedContentTypeError(CrawlError):
    def __init__(self, content_type: str) -> None:
        super().__init__(
            "UNSUPPORTED_CONTENT_TYPE",
            f"暂不支持的内容类型：{content_type or 'unknown'}，仅支持 HTML 页面",
            retryable=False,
        )


class ResponseTooLargeError(CrawlError):
    def __init__(self, max_bytes: int) -> None:
        super().__init__(
            "RESPONSE_TOO_LARGE",
            f"响应体超过 {max_bytes // 1024} KB 上限",
            retryable=False,
        )


class TooManyRedirectsError(CrawlError):
    def __init__(self, limit: int) -> None:
        super().__init__("TOO_MANY_REDIRECTS", f"重定向次数超过 {limit} 次", retryable=False)


class ParseFailedError(CrawlError):
    def __init__(self, message: str = "页面解析失败") -> None:
        super().__init__("PARSE_FAILED", message, retryable=False)
