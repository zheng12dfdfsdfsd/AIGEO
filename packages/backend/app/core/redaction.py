"""统一脱敏工具：凭据、Cookie、签名与敏感查询参数。

安全验收要求同一套规则覆盖四类出口：

1. **调用上游**：4xx/5xx 响应体可能回显请求头（ Authorization / Cookie ）或
   签名参数，进入 ``PlatformError`` 前先脱敏；
2. **异常包装**：``PlatformError`` / ``CrawlError`` / ``ApiError`` 的 message；
3. **日志**：``httpx`` 会以 INFO 打印完整 URL，``uvicorn.access`` 会把整条请求行
   （含所有 GET 查询参数）写盘，豆包 ``a_bogus``、千问 ``sign`` 等签名在查询串里，
   必须在 Handler 层过滤；查询参数可能被多层百分号编码（``%3D`` / ``%253B``），
   因此按「任意层编码的分隔符」拆分并逐段脱敏；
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
# 文本中的查询串：? / # / ; 或 %3B 开头，body 只取到空白、引号或 < >。
_TEXT_QUERY_RE = re.compile(r"(?i)(?P<lead>[?#;]|%3b)(?P<body>[^\s#\"'<>]*)")
_KV_RE = re.compile(
    r"(?i)\b(?P<key>[A-Za-z0-9_.-]+)" + _KEY_VALUE_SEPARATOR
    + rf"(?P<value>[^{_VALUE_STOP},}}\[\]]+)"
)

# 分隔符在任意层百分号编码下的写法：%3B / %253B / %25253B ……
# 一个字符编码 d 次的形式是「%」+「25」*(d-1) + 十六进制码位，
# 所以 `%(?:25)*(?:26|3b|3d|3f|23)` 一次就能匹配任意层。访问日志里的
# `%3D`、`%253B`、`%3F`、`%26`、`%23` 都属于这一类。
_DELIM_TOKEN_RE = re.compile(r"%(?:25)*(?:26|3b|3d|3f|23)|[&;?#=]", re.IGNORECASE)
_ENCODED_DELIM_RE = re.compile(r"%(?:25)*(?:26|3b|3d|3f|23)", re.IGNORECASE)
_SPLIT_CHARS = frozenset("&;?#")
# 最多下钻四层百分号编码，覆盖 `%253B`、`%25253B` 等嵌套形式，同时防止恶意深嵌套。
_MAX_DECODE_LAYERS = 4


def _delim_char(token: str) -> str:
    if token.startswith("%"):
        return chr(int(token[-2:], 16))
    return token


def _delim_level(token: str) -> int:
    """分隔符自身的编码层数：`=` 为 0、`%3D` 为 1、`%253D` 为 2。"""
    if token.startswith("%"):
        return token[1:-2].count("25") + 1
    return 0


def _decode_layers(value: str) -> str:
    """逐层百分号解码，用于识别被编码的键名（%74oken / %2574oken）。"""
    current = value
    for _ in range(_MAX_DECODE_LAYERS):
        decoded = unquote(current)
        if decoded == current:
            break
        current = decoded
    return current


def _encode_redacted(level: int) -> str:
    """按分隔符的编码层级输出同层级的 [REDACTED]，避免二次编码错位。"""
    encoded = REDACTED
    for _ in range(max(1, level)):
        encoded = quote(encoded, safe="")
    return encoded


def _redact_param_value(value: str, replacement: str) -> str:
    """只替换值本身，遇到终止符立即停止，避免吞掉后续中文文案。"""
    stop = _VALUE_STOP_RE.search(value)
    if stop:
        return f"{replacement}{value[stop.start() :]}"
    return replacement


def _redact_query_segment(segment: str, *, encode_value: bool, depth: int) -> str:
    """处理单个 key=value 片段；非敏感键的值若是编码后的嵌套 URL 则继续下钻。"""
    if not segment:
        return segment
    separator = next(
        (
            match
            for match in _DELIM_TOKEN_RE.finditer(segment)
            if _delim_char(match.group(0)) == "="
        ),
        None,
    )
    if separator is None:
        return segment
    key = segment[: separator.start()]
    value = segment[separator.end() :]
    token = separator.group(0)
    if is_sensitive_key(_decode_layers(key)):
        level = _delim_level(token)
        replacement = _encode_redacted(level) if encode_value or level > 0 else REDACTED
        return f"{key}{token}{_redact_param_value(value, replacement)}"
    if _ENCODED_DELIM_RE.search(value):
        # site_url=http%3A%2F%2F…%3Fa%3D1%253Btoken%3DXXX：值本身是编码后的 URL，
        # 下钻一层继续按同一套规则脱敏。
        nested = _redact_query_string(value, encode_value=encode_value, depth=depth + 1)
        return f"{key}{token}{nested}"
    return segment


def _redact_query_string(text: str, *, encode_value: bool, depth: int = 0) -> str:
    """按任意层编码的 & ; ? # 拆分参数逐个脱敏，保留分隔符与非敏感参数原样。"""
    if depth > _MAX_DECODE_LAYERS:
        return text
    pieces: list[str] = []
    cursor = 0
    for match in _DELIM_TOKEN_RE.finditer(text):
        token = match.group(0)
        if _delim_char(token) not in _SPLIT_CHARS:
            continue
        pieces.append(
            _redact_query_segment(
                text[cursor : match.start()], encode_value=encode_value, depth=depth
            )
        )
        pieces.append(token)
        cursor = match.end()
    pieces.append(_redact_query_segment(text[cursor:], encode_value=encode_value, depth=depth))
    return "".join(pieces)


def _redact_json_pair(match: re.Match[str]) -> str:
    if not is_sensitive_key(match.group("key")):
        return match.group(0)
    return f"{match.group('prefix')}{REDACTED}{match.group('suffix')}"


def _redact_header(match: re.Match[str]) -> str:
    return f"{match.group('key')}: {REDACTED}"


def _redact_text_query(match: re.Match[str]) -> str:
    return f"{match.group('lead')}{_redact_query_string(match.group('body'), encode_value=False)}"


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
    query = _redact_query_string(parts.query, encode_value=True)
    fragment = _redact_query_string(parts.fragment, encode_value=True)
    if netloc == parts.netloc and query == parts.query and fragment == parts.fragment:
        # 无敏感参数时原样返回，避免 urlencode 改写非敏感参数的编码形式。
        return str(url)
    return urlunsplit((parts.scheme, netloc, parts.path, query, fragment))


# 脱敏内部为保持编码层级会输出 %5BREDACTED%5D（多层为 %255B…）。
# 展示出口只还原这个标记本身，不 unquote 其他参数，避免改变非敏感参数编码。
_ENCODED_MARKER_RE = re.compile(r"(?:%25)*%5BREDACTED(?:%25)*%5D", re.IGNORECASE)


def display_url(url: str | None) -> str:
    """序列化出口的 URL：脱敏后把编码过的 [REDACTED] 标记解码为可读形式。"""
    return _ENCODED_MARKER_RE.sub(REDACTED, redact_url(url))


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
    """给根 Handler 与常见框架 logger 安装过滤器（可重复调用）。

    ``uvicorn.access`` 默认 ``propagate=False``，请求行只经它自己的 Handler 输出，
    因此必须同时挂到该 logger 及其 Handler；``app`` 的子 logger 则依赖根 Handler。
    """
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
