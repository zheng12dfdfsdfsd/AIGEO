"""可执行 URL 的静态加密（Fernet / AES-GCM）。

诊断任务需要原始 URL 才能抓取，但落库不能出现明文凭据：

1. **写入**：原始 URL 用 ``GEO_URL_SEAL_KEY`` 加密后单独存
   ``audits.fetch_url_sealed``，展示字段仍全部走 ``app.core.redaction``；
2. **读取**：Worker 解密后抓取；解密失败按不可执行处理，不回退到含
   ``[REDACTED]`` 的地址去抓；
3. **出口**：密文列不进任何契约响应，日志、任务事件、告警只使用脱敏值。

密钥格式为 Fernet key（base64url 编码的 32 字节）。未配置时允许启动，
但带签名参数的 URL 会被拒绝，避免静默降级成不可执行地址。
"""

from __future__ import annotations

import base64
import binascii
from functools import lru_cache
from urllib.parse import parse_qsl, urlsplit

from cryptography.fernet import Fernet, InvalidToken

from app.core.redaction import REDACTED, is_sensitive_key


class UrlSealKeyError(ValueError):
    """``GEO_URL_SEAL_KEY`` 缺失或格式不合法（启动阶段直接失败）。"""


class UrlSealError(Exception):
    """密文无法解密：密钥不匹配或被篡改。"""


def validate_seal_key(raw: str) -> None:
    """校验密钥格式；空串表示未配置，由调用方决定是否拒绝签名 URL。"""
    value = (raw or "").strip()
    if not value:
        return
    try:
        decoded = base64.urlsafe_b64decode(value.encode("ascii"))
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise UrlSealKeyError(
            "GEO_URL_SEAL_KEY 必须是 base64url 编码的 Fernet 密钥"
        ) from exc
    if len(decoded) != 32:
        raise UrlSealKeyError(
            f"GEO_URL_SEAL_KEY 解码后必须是 32 字节，当前 {len(decoded)} 字节"
        )


@lru_cache(maxsize=4)
def _fernet(key: str) -> Fernet:
    validate_seal_key(key)
    return Fernet(key.strip().encode("ascii"))


def seal_url(url: str, key: str) -> str:
    """加密可执行地址；``key`` 必须已通过启动校验。"""
    return _fernet(key).encrypt(url.encode("utf-8")).decode("ascii")


def open_sealed_url(token: str, key: str) -> str:
    """解密可执行地址；密钥缺失、密文被篡改或换钥都会抛 ``UrlSealError``。"""
    if not (key or "").strip():
        raise UrlSealError("未配置 GEO_URL_SEAL_KEY")
    try:
        return _fernet(key).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise UrlSealError("可执行地址解密失败") from exc


def requires_seal(url: str) -> bool:
    """URL 是否带凭据型查询参数（这类地址必须加密才能落库执行）。"""
    query = urlsplit(url).query
    return any(is_sensitive_key(key) for key, _ in parse_qsl(query, keep_blank_values=True))


def is_redacted_url(url: str | None) -> bool:
    """地址是否已被脱敏（含 ``[REDACTED]``），这种地址不可执行。"""
    text = (url or "").lower()
    return REDACTED.lower() in text or "%5bredacted%5d" in text
