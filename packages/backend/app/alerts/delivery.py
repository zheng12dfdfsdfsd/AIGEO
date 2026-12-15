"""告警外发：SMTP / webhook 投递、签名与目标地址拦截。

安全边界（ARCHITECTURE §12）：

- 密码与 webhook secret 只以 Fernet 密文落库，指纹取密文 SHA-256 前 16 位；
- 外发前解析目标地址，命中私网/回环/链路本地/元数据地址且不在
  ``ALERT_DELIVERY_TARGET_ALLOWLIST`` 时返回 ``DELIVERY_TARGET_BLOCKED``，
  并且不发起请求；
- webhook 不跟随重定向，避免 30x 跳转到内网；
- 签名头 ``X-GEO-Signature: t=<unix>,v1=<hmac>``，签名串为 ``<t>.<body>``，
  接收方按时间窗校验防重放。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import smtplib
import socket
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import Settings
from app.core.redaction import REDACTED, display_url, redact_text
from app.core.url_seal import UrlSealError, open_sealed_url, seal_url
from app.crawler.netguard import resolve_addresses

ERROR_DELIVERY_FAILED = "ALERT_DELIVERY_FAILED"
ERROR_TARGET_BLOCKED = "DELIVERY_TARGET_BLOCKED"

_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_RESERVED_HEADERS = frozenset(
    {
        "content-type",
        "content-length",
        "host",
        "user-agent",
        "x-geo-signature",
        "x-geo-timestamp",
    }
)
_USER_AGENT = "AIGEO-Alert/1.0"


class DeliveryTargetBlocked(Exception):
    """外发目标命中私网/回环/元数据地址且不在白名单。"""


class DeliveryConfigInvalid(ValueError):
    """渠道投递配置不合法（不落库）。"""


@dataclass(frozen=True)
class DeliveryResult:
    ok: bool
    http_status: int | None = None
    smtp_error: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    latency_ms: int = 0


def fingerprint_sealed(sealed: str | None) -> str | None:
    """密文指纹：SHA-256 前 16 位（不暴露明文，也不可用于还原）。"""
    if not sealed:
        return None
    return hashlib.sha256(sealed.encode("ascii")).hexdigest()[:16]


def seal_secret(secret: str, key: str) -> tuple[str, str]:
    """密封凭据并返回 ``(密文, 指纹)``。"""
    sealed = seal_url(secret, key)
    return sealed, fingerprint_sealed(sealed) or ""


def open_secret(sealed: str | None, key: str) -> str | None:
    """解密凭据；未配置返回 ``None``，密钥不匹配抛 ``UrlSealError``。"""
    if not sealed:
        return None
    return open_sealed_url(sealed, key)


def public_config(kind: str, config: dict[str, Any]) -> dict[str, Any]:
    """接口回显配置：去掉密码/secret，webhook 自定义头只保留名称。"""
    if kind == "email":
        return {
            "smtp_host": config.get("smtp_host", ""),
            "smtp_port": config.get("smtp_port", 587),
            "tls_mode": config.get("tls_mode", "starttls"),
            "username": config.get("username"),
            "from_address": config.get("from_address", ""),
            "to": list(config.get("to") or []),
        }
    headers = config.get("headers") or {}
    return {
        "url": display_url(str(config.get("url", ""))),
        "headers": {str(name): REDACTED for name in headers},
    }


def normalize_email_config(payload) -> tuple[dict[str, Any], str | None, bool]:
    """校验 SMTP 配置；返回 ``(公开配置, 密码, 是否显式传了 password)``。"""
    host = payload.smtp_host.strip()
    if not host or "://" in host or "/" in host or any(ch.isspace() for ch in host):
        raise DeliveryConfigInvalid("smtp_host 必须是纯主机名或 IP")
    from_address = payload.from_address.strip()
    if "@" not in from_address or any(ch.isspace() for ch in from_address):
        raise DeliveryConfigInvalid("from_address 不是合法邮箱地址")
    recipients = [item.strip() for item in payload.to if item.strip()]
    if not recipients:
        raise DeliveryConfigInvalid("to 至少需要一个收件地址")
    for address in recipients:
        if "@" not in address or any(ch.isspace() for ch in address):
            raise DeliveryConfigInvalid(f"收件地址不合法：{address}")
    if payload.username and not payload.username.strip():
        raise DeliveryConfigInvalid("username 不能为空白")
    config = {
        "smtp_host": host,
        "smtp_port": payload.smtp_port,
        "tls_mode": payload.tls_mode,
        "username": (payload.username or "").strip() or None,
        "from_address": from_address,
        "to": recipients,
    }
    provided = "password" in payload.model_fields_set
    password = payload.password if provided else None
    return config, (password or None), provided


def normalize_webhook_config(payload) -> tuple[dict[str, Any], str | None, bool]:
    """校验 webhook 配置；返回 ``(公开配置, secret, 是否显式传了 secret)``。"""
    raw_url = payload.url.strip()
    try:
        parts = urlsplit(raw_url)
    except ValueError as exc:
        raise DeliveryConfigInvalid("webhook url 不合法") from exc
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise DeliveryConfigInvalid("webhook url 必须是 http(s) 绝对地址")
    if parts.username or parts.password:
        raise DeliveryConfigInvalid("webhook url 不允许携带 userinfo 凭据")
    headers: dict[str, str] = {}
    for name, value in (payload.headers or {}).items():
        normalized = name.strip()
        if not _HEADER_NAME_RE.match(normalized):
            raise DeliveryConfigInvalid(f"自定义头名称不合法：{name}")
        if normalized.lower() in _RESERVED_HEADERS:
            raise DeliveryConfigInvalid(f"自定义头 {normalized} 为保留头，不允许覆盖")
        if "\r" in value or "\n" in value:
            raise DeliveryConfigInvalid(f"自定义头 {normalized} 的值不能包含换行")
        headers[normalized] = value
    config = {"url": raw_url, "headers": headers}
    provided = "secret" in payload.model_fields_set
    secret = payload.secret if provided else None
    return config, (secret or None), provided


def ensure_target_allowed(host: str, settings: Settings) -> None:
    """解析目标主机并拦截非公网地址；白名单按主机名或解析后的 IP 精确匹配。"""
    key = (host or "").strip().strip("[]").lower()
    if not key:
        raise DeliveryTargetBlocked("外发目标为空")
    allowed = settings.alert_delivery_allow_hosts
    if key in allowed:
        return
    try:
        addresses = resolve_addresses(key)
    except socket.gaierror as exc:
        raise DeliveryTargetBlocked(f"外发目标无法解析：{key}") from exc
    if any(str(address) in allowed for address in addresses):
        return
    blocked = [str(address) for address in addresses if not address.is_global]
    if blocked:
        raise DeliveryTargetBlocked(
            f"外发目标 {key} 解析到非公网地址 {blocked[0]}，已拦截"
        )


def sign_webhook(secret: str, body: str, timestamp: int) -> str:
    """生成 ``t=<unix>,v1=<hex>`` 签名头。"""
    message = f"{timestamp}.{body}".encode()
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify_webhook_signature(
    secret: str,
    body: str,
    header: str | None,
    *,
    now: float | None = None,
    tolerance_seconds: int = 300,
) -> bool:
    """校验签名与时间窗；供接收方/测试使用。"""
    if not header:
        return False
    parts: dict[str, str] = {}
    for item in header.split(","):
        key, separator, value = item.strip().partition("=")
        if separator:
            parts[key] = value
    try:
        timestamp = int(parts["t"])
        provided = parts["v1"]
    except (KeyError, ValueError):
        return False
    current = int(now if now is not None else time.time())
    if abs(current - timestamp) > tolerance_seconds:
        return False
    expected = hmac.new(
        secret.encode(),
        f"{timestamp}.{body}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided, expected)


def _latency_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def send_webhook(
    config: dict[str, Any],
    secret: str | None,
    payload: dict[str, Any],
    settings: Settings,
    *,
    now: datetime | None = None,
) -> DeliveryResult:
    """投递一次 webhook；目标被拦截时抛 ``DeliveryTargetBlocked``。"""
    started = time.monotonic()
    url = str(config.get("url") or "")
    parts = urlsplit(url)
    host = parts.hostname or ""
    ensure_target_allowed(host, settings)

    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    timestamp = int((now or datetime.now(UTC)).timestamp())
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": _USER_AGENT,
        "X-GEO-Timestamp": str(timestamp),
    }
    headers.update(
        {str(name): str(value) for name, value in (config.get("headers") or {}).items()}
    )
    if secret:
        headers["X-GEO-Signature"] = sign_webhook(secret, body, timestamp)

    try:
        with httpx.Client(
            timeout=httpx.Timeout(settings.alert_delivery_timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = client.post(url, content=body.encode("utf-8"), headers=headers)
    except httpx.TimeoutException:
        return DeliveryResult(
            ok=False,
            error_code=ERROR_DELIVERY_FAILED,
            error_message=f"webhook 请求超时（{settings.alert_delivery_timeout_seconds}s）",
            latency_ms=_latency_ms(started),
        )
    except httpx.HTTPError as exc:
        return DeliveryResult(
            ok=False,
            error_code=ERROR_DELIVERY_FAILED,
            error_message=redact_text(f"webhook 网络错误：{exc.__class__.__name__}"),
            latency_ms=_latency_ms(started),
        )

    if 200 <= response.status_code < 300:
        return DeliveryResult(
            ok=True,
            http_status=response.status_code,
            latency_ms=_latency_ms(started),
        )
    detail = redact_text(response.text or "").strip().replace("\n", " ")[:200]
    return DeliveryResult(
        ok=False,
        http_status=response.status_code,
        error_code=ERROR_DELIVERY_FAILED,
        error_message=f"webhook 返回 HTTP {response.status_code}"
        + (f"：{detail}" if detail else ""),
        latency_ms=_latency_ms(started),
    )


def send_email(
    config: dict[str, Any],
    password: str | None,
    *,
    subject: str,
    body: str,
    settings: Settings,
) -> DeliveryResult:
    """投递一次邮件；目标被拦截时抛 ``DeliveryTargetBlocked``。"""
    started = time.monotonic()
    host = str(config.get("smtp_host") or "")
    ensure_target_allowed(host, settings)

    message = EmailMessage()
    message["From"] = str(config.get("from_address") or "")
    message["To"] = ", ".join(str(item) for item in config.get("to") or [])
    message["Subject"] = subject
    message.set_content(body)

    timeout = settings.alert_delivery_timeout_seconds
    tls_mode = str(config.get("tls_mode") or "starttls")
    port = int(config.get("smtp_port") or 587)
    username = config.get("username")
    try:
        if tls_mode == "ssl":
            client: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout)
        else:
            client = smtplib.SMTP(host, port, timeout=timeout)
        try:
            client.ehlo()
            if tls_mode == "starttls":
                client.starttls()
                client.ehlo()
            if username and password:
                client.login(str(username), password)
            client.send_message(message)
        finally:
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                client.close()
    except (smtplib.SMTPException, OSError) as exc:
        detail = redact_text(str(exc)).strip()[:500]
        return DeliveryResult(
            ok=False,
            smtp_error=detail or exc.__class__.__name__,
            error_code=ERROR_DELIVERY_FAILED,
            error_message="SMTP 投递失败",
            latency_ms=_latency_ms(started),
        )
    return DeliveryResult(ok=True, latency_ms=_latency_ms(started))


def send_to_channel(
    *,
    kind: str,
    config: dict[str, Any],
    sealed_secret: str | None,
    payload: dict[str, Any],
    settings: Settings,
    now: datetime | None = None,
) -> DeliveryResult:
    """按渠道类型投递；解密失败按投递失败返回，不回退明文。"""
    try:
        secret = open_secret(sealed_secret, settings.geo_url_seal_key)
    except UrlSealError:
        return DeliveryResult(
            ok=False,
            error_code=ERROR_DELIVERY_FAILED,
            error_message="渠道凭据无法解密（密钥不匹配）",
        )
    if kind == "email":
        return send_email(
            config,
            secret,
            subject=str(payload.get("subject") or "AIGEO 告警"),
            body=str(payload.get("body") or ""),
            settings=settings,
        )
    if kind == "webhook":
        return send_webhook(config, secret, payload, settings, now=now)
    return DeliveryResult(
        ok=False,
        error_code=ERROR_DELIVERY_FAILED,
        error_message=f"不支持的渠道类型：{kind}",
    )
