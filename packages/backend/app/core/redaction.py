"""统一脱敏工具：凭据、Cookie、签名与敏感查询参数。

安全验收要求同一套规则覆盖四类出口：

1. **调用上游**：4xx/5xx 响应体可能回显请求头（ Authorization / Cookie ）或
   签名参数，进入 ``PlatformError`` 前先脱敏；
2. **异常包装**：``PlatformError`` / ``CrawlError`` / ``ApiError`` 的 message；
3. **日志**：``httpx`` 会以 INFO 打印完整 URL，豆包 ``a_bogus``、千问 ``sign``
   等签名在查询串里，必须在 Handler 层过滤；
4. **序列化出口**：API 错误信封、测量/审计结果、数据库 error_message。

脱敏只把敏感值替换成 ``[REDACTED]``，不改变字段结构与长度上限，避免调用方
因为脱敏而解析失败。
"""

from __future__ import annotations

import logging
import re
import traceback
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, unquote, urlsplit, urlunsplit

REDACTED = "[REDACTED]"

# 精确匹配的敏感键（先做 normalize：小写并去掉非字母数字）。
_EXACT_KEYS = frozenset(
    {
        "authorization",
        "proxyauthorization",
        "apikey",
        "xapikey",
        "xapitoken",
        "cookie",
        "setcookie",
        "token",
        "accesstoken",
        "refreshtoken",
        "idtoken",
        "password",
        "passwd",
        "secret",
        "clientsecret",
        "signature",
        "sign",
        "sig",
        "nonce",
        "timestamp",
        "abogus",
        "frontiersign",
        "mstoken",
        "ttwid",
        "csrf",
        "csrftoken",
        "passportcsrftoken",
        "sessionid",
        "session",
        "svwebid",
        "deviceid",
    }
)

# 以这些词结尾的键一律视为敏感（覆盖 x-tt-passport-csrf-token、api_sig 等变体）。
_SENSITIVE_SUFFIXES = (
    "token",
    "secret",
    "password",
    "passwd",
    "apikey",
    "cookie",
    "signature",
    "sign",
    "sig",
)

# 以这些词开头的键也视为敏感（覆盖 sig_v1 / signatureV2 等版本化变体）；
# 用「后接分隔符、数字或结尾」限定，避免把 signal / sigma 误判为签名。
_SENSITIVE_PREFIX_RE = re.compile(r"^(?:sig|signature)(?:v\d+)?(?:[._-]|\d|$)")

# 按分隔符切分后的敏感片段（覆盖 x-signature、api_sig 等多段式键名）。
_SENSITIVE_SEGMENTS = frozenset({"sig", "sign", "signature", "sigs"})

# 这些常见英文词以 sign/sig 结尾但语义无关，避免误伤 design / assign 等参数。
_BENIGN_SIGN_WORDS = frozenset(
    {
        "design",
        "designs",
        "redesign",
        "assign",
        "assigns",
        "reassign",
        "resign",
        "cosign",
        "consign",
    }
)

_KEY_VALUE_SEPARATOR = r"\s*[:=]\s*"


def _normalize_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (key or "").lower())


def is_sensitive_key(key: str) -> bool:
    """键名是否包含凭据或签名信息（大小写、下划线、连字符均归一）。"""
    raw = unquote(key or "").lower()
    normalized = _normalize_key(raw)
    if not normalized:
        return False
    if normalized in _EXACT_KEYS:
        return True
    if normalized in _BENIGN_SIGN_WORDS:
        return False
    if normalized.endswith(_SENSITIVE_SUFFIXES):
        return True
    if _SENSITIVE_PREFIX_RE.match(raw):
        return True
    segments = [item for item in re.split(r"[^a-z0-9]+", raw) if item]
    return any(item in _SENSITIVE_SEGMENTS for item in segments)


_JSON_PAIR_RE = re.compile(
    r'(?P<prefix>"(?P<key>[^"]+)"\s*:\s*")(?P<value>[^"]*)(?P<suffix>")'
)
_HEADER_RE = re.compile(
    r"(?i)\b(?P<key>authorization|proxy-authorization|cookie|set-cookie|"
    r"x-api-token|x-api-key|api-key)\b\s*:\s*(?P<value>[^\r\n]+)"
)
_BEARER_RE = re.compile(
    r"(?i)\b(?P<scheme>bearer|basic|digest)\s+(?P<value>[A-Za-z0-9._~+/=-]{6,})"
)
# 参数值终止符：空白、& / ;、中英文标点与引号。只替换值本身，保留后续文案。
_VALUE_STOP = r"\s&;，。；、（）()\"'“”‘’"
_VALUE_STOP_RE = re.compile(rf"[{_VALUE_STOP}]")
_ENCODED_REDACTED = quote(REDACTED, safe="")
_ENCODED_SEPARATOR_RE = re.compile(r"(?i)(%3b)")
_PARAM_SEPARATOR_RE = re.compile(r"([&;])")
# 文本中的查询串：? / # / ; 或 %3B 开头，body 只取到空白、引号或 < >。
_TEXT_QUERY_RE = re.compile(r"(?i)(?P<lead>[?#;]|%3b)(?P<body>[^\s#\"'<>]*)")
_KV_RE = re.compile(
    r"(?i)\b(?P<key>[A-Za-z0-9_.-]+)" + _KEY_VALUE_SEPARATOR
    + rf"(?P<value>[^{_VALUE_STOP},}}\[\]]+)"
)


def _redact_param_value(value: str, *, encode_value: bool) -> str:
    """只替换值本身，遇到终止符立即停止，避免吞掉后续中文文案。"""
    stop = _VALUE_STOP_RE.search(value)
    tail = ""
    if stop:
        value, tail = value[: stop.start()], value[stop.start() :]
    replacement = _ENCODED_REDACTED if encode_value else REDACTED
    return f"{replacement}{tail}"


def _redact_param_part(part: str, *, encode_value: bool) -> str:
    if "=" not in part:
        return part
    key, value = part.split("=", 1)
    if is_sensitive_key(key):
        return f"{key}={_redact_param_value(value, encode_value=encode_value)}"
    if _ENCODED_SEPARATOR_RE.search(value):
        # a=1%3Btoken=SECRET：编码分号后的参数同样要脱敏；
        # 但敏感键的值在上面已整体替换，不会被再次拆分。
        chunks = _ENCODED_SEPARATOR_RE.split(value)
        rebuilt: list[str] = []
        for index, chunk in enumerate(chunks):
            if _ENCODED_SEPARATOR_RE.fullmatch(chunk) or index == 0:
                rebuilt.append(chunk)
            else:
                rebuilt.append(_redact_param_part(chunk, encode_value=True))
        return f"{key}=" + "".join(rebuilt)
    return part


def _redact_params(text: str, *, encode_value: bool) -> str:
    """按 & / ; 拆分参数逐个脱敏，保留原始分隔符与非敏感参数。"""
    pieces = _PARAM_SEPARATOR_RE.split(text)
    return "".join(
        piece if piece in ("&", ";") else _redact_param_part(piece, encode_value=encode_value)
        for piece in pieces
    )


def _redact_json_pair(match: re.Match[str]) -> str:
    if not is_sensitive_key(match.group("key")):
        return match.group(0)
    return f"{match.group('prefix')}{REDACTED}{match.group('suffix')}"


def _redact_header(match: re.Match[str]) -> str:
    return f"{match.group('key')}: {REDACTED}"


def _redact_text_query(match: re.Match[str]) -> str:
    return f"{match.group('lead')}{_redact_params(match.group('body'), encode_value=False)}"


def _redact_kv(match: re.Match[str]) -> str:
    if not is_sensitive_key(match.group("key")):
        return match.group(0)
    original = match.group(0)
    separator = "=" if "=" in original else ":"
    return f"{match.group('key')}{separator}{REDACTED}"


def redact_text(value: str | None) -> str:
    """对任意文本做脱敏；空值返回空串，便于直接写入 NOT NULL 字段。"""
    if not value:
        return ""
    text = str(value)
    text = _JSON_PAIR_RE.sub(_redact_json_pair, text)
    text = _HEADER_RE.sub(_redact_header, text)
    text = _BEARER_RE.sub(lambda match: f"{match.group('scheme')} {REDACTED}", text)
    text = _TEXT_QUERY_RE.sub(_redact_text_query, text)
    text = _KV_RE.sub(_redact_kv, text)
    return text


def redact_url(url: str | None) -> str:
    """脱敏 URL：去掉 userinfo，并处理 query 与 fragment 中的敏感参数。

    支持 ``&`` / ``;`` 分隔、``%3B`` 编码分隔符与编码后的键名；无敏感参数时
    原样返回，避免改写非敏感参数的编码形式。
    """
    if not url:
        return ""
    try:
        parts = urlsplit(str(url))
    except ValueError:
        return redact_text(str(url))
    if not parts.scheme and not parts.netloc:
        return redact_text(str(url))

    netloc = parts.netloc
    if "@" in netloc:
        netloc = netloc.rsplit("@", 1)[1]
    query = _redact_params(parts.query, encode_value=True)
    fragment = _redact_params(parts.fragment, encode_value=True)
    if netloc == parts.netloc and query == parts.query and fragment == parts.fragment:
        # 无敏感参数时原样返回，避免 urlencode 改写非敏感参数的编码形式。
        return str(url)
    return urlunsplit((parts.scheme, netloc, parts.path, query, fragment))


def redact_value(value: Any) -> Any:
    """递归脱敏任意 JSON 结构（dict/list/tuple/str）。"""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {
            key: REDACTED if is_sensitive_key(str(key)) else redact_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item) for item in value)
    return value


class RedactionFilter(logging.Filter):
    """日志过滤器：同时处理消息参数与异常堆栈。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        elif isinstance(record.msg, Mapping):
            record.msg = redact_value(record.msg)
        if record.args:
            record.args = _redact_args(record.args)
        if record.exc_info and not record.exc_text:
            record.exc_text = redact_text(
                "".join(traceback.format_exception(*record.exc_info))
            )
        return True


def _redact_args(args: Any) -> Any:
    if isinstance(args, tuple):
        return tuple(_redact_arg(item) for item in args)
    if isinstance(args, Mapping):
        return redact_value(args)
    return _redact_arg(args)


def _redact_arg(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return redact_value(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    # httpx 日志参数是 httpx.URL 对象而不是 str，必须先转字符串再脱敏，
    # 否则签名查询参数会原样写进日志。
    return redact_text(str(value))


_FILTER = RedactionFilter()


def _attach(logger: logging.Logger) -> None:
    if not any(isinstance(item, RedactionFilter) for item in logger.filters):
        logger.addFilter(_FILTER)
    for handler in logger.handlers:
        if not any(isinstance(item, RedactionFilter) for item in handler.filters):
            handler.addFilter(_FILTER)


def install_redaction_filter() -> None:
    """给根 Handler 与常见框架 logger 安装过滤器（可重复调用）。"""
    _attach(logging.getLogger())
    for name in (
        "app",
        "httpx",
        "httpcore",
        "uvicorn",
        "uvicorn.access",
        "uvicorn.error",
    ):
        _attach(logging.getLogger(name))
