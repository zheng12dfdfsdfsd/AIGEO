"""访问日志脱敏验收：多层百分号编码的凭据不能在 uvicorn.access 等出口出现。

真实泄漏行（修复前 uvicorn.access 原样输出）::

    GET /api/v1/indexing/checks?site_url=http%3A%2F%2F127.0.0.1%3A8099%2F...
        %3Fa%3D1%253Btoken%3DOKTOKEN HTTP/1.1

脱敏器只认单层 ``%3B``，把 ``%253B`` / ``%3D`` 当成普通字符，导致 token 明文落盘。
本文件覆盖：任意层编码的键与分隔符、嵌套两层编码、混合编码、默认启动下的
访问日志、以及其余日志出口是否挂了同一过滤器。
"""

from __future__ import annotations

import io
import logging
import logging.config
import os
import socket
import subprocess
import sys
import time
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
import uvicorn.config

from app.config import Settings
from app.core.logging_setup import configure_logging
from app.core.redaction import (
    RedactionFilter,
    redact_text,
    redact_url,
)
from app.db.migrations import upgrade_to_head
from tests.conftest import URL_SEAL_KEY

BACKEND_ROOT = Path(__file__).resolve().parents[1]

# 真实泄漏请求行中的敏感值。
LEAK_TOKEN = "OKTOKEN"

NESTED_TWO_LAYER = "TWO_LAYER_TOKEN"
MIXED_LAYER = "MIXED_LAYER_TOKEN"


def _nested_site_url(token: str, *, sep: str = "%253B", eq: str = "%3D", key: str = "token") -> str:
    """把 ``http://h/p?a=1;<key>=<token>`` 编码后塞进 site_url，模拟前端二次编码。"""
    inner = f"http%3A%2F%2F127.0.0.1%3A8099%2Farticle%3Fa%3D1{sep}{key}{eq}{token}"
    return f"/api/v1/indexing/checks?site_url={inner}"


def _assert_no_plaintext(text: str, secrets: tuple[str, ...]) -> None:
    for secret in secrets:
        assert secret not in text, f"发现未脱敏敏感值：{secret}"


@pytest.mark.parametrize(
    ("request_line", "secrets", "preserved"),
    [
        (
            # 修复前真实泄漏的请求行（%3D + %253B）
            _nested_site_url(LEAK_TOKEN) + "&limit=5",
            (LEAK_TOKEN,),
            ("limit=5", "a%3D1", "site_url="),
        ),
        (
            # 嵌套两层编码：分隔符与等号都被编码两次
            _nested_site_url(NESTED_TWO_LAYER, sep="%25253B", eq="%253D") + "&keep=design",
            (NESTED_TWO_LAYER,),
            ("keep=design", "a%3D1", "site_url="),
        ),
        (
            # 混合编码：等号一次编码、分号两次编码、键名本身编码
            _nested_site_url(MIXED_LAYER, sep="%253B", eq="%3D", key="%2574oken")
            + "&limit=5&keep=design",
            (MIXED_LAYER,),
            ("limit=5", "keep=design", "a%3D1"),
        ),
    ],
)
def test_request_line_with_encoded_token_is_fully_redacted(
    request_line: str, secrets: tuple[str, ...], preserved: tuple[str, ...]
) -> None:
    line = f"GET {request_line} HTTP/1.1"
    sanitized = redact_text(line)
    _assert_no_plaintext(sanitized, secrets)
    assert "REDACTED" in sanitized
    for fragment in preserved:
        assert fragment in sanitized, f"非敏感参数被改写：{fragment} -> {sanitized}"
    # 请求方法与协议版本等前后文不能被吃掉
    assert sanitized.startswith("GET /api/v1/indexing/checks?")
    assert sanitized.endswith(" HTTP/1.1")


def test_redact_url_supports_multi_layer_decoding_but_keeps_clean_url() -> None:
    url = "http://h/p?site_url=http%3A%2F%2Fh%2Fp%3Fa%3D1%253Btoken%3D" + LEAK_TOKEN + "&limit=5"
    redacted = redact_url(url)
    assert LEAK_TOKEN not in redacted
    assert "limit=5" in redacted
    # 值按分隔符同层编码，不会出现 %255B 之类的二次编码错位
    assert "token%3D%5BREDACTED%5D" in redacted

    # 全部参数非敏感时保持字节级不变（不改写原有编码风格）
    for clean in (
        "http://h/p?design=keep&page=2%3B3#top",
        "http://h/p?a=1%3Bdesign=keep",
        "http://h/p?keep=1",
    ):
        assert redact_url(clean) == clean


def test_encoded_sensitive_keys_are_recognized() -> None:
    for key in ("%74oken", "%2574oken", "TOKEN", "%53IGN"):
        url = f"http://h/p?{key}=KEY_SECRET&keep=design"
        redacted = redact_url(url)
        assert "KEY_SECRET" not in redacted, f"{key} 未被识别为敏感键"
        assert "keep=design" in redacted


def test_redaction_filter_is_idempotent_on_already_sanitized_line() -> None:
    line = f"GET {_nested_site_url(LEAK_TOKEN)}&limit=5 HTTP/1.1"
    once = redact_text(line)
    twice = redact_text(once)
    assert once == twice
    assert LEAK_TOKEN not in twice


@pytest.fixture()
def uvicorn_default_logging(monkeypatch):
    """按 uvicorn 默认 LOGGING_CONFIG 装配日志，测试结束后恢复现场。

    日志流指向内存 StringIO，避免与 pytest 的捕获层互相干扰。
    """
    names = ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpcore", "app")
    root = logging.getLogger()
    saved_root = (list(root.handlers), root.level, list(root.filters))
    saved = {
        name: (
            list(logging.getLogger(name).handlers),
            logging.getLogger(name).level,
            list(logging.getLogger(name).filters),
            logging.getLogger(name).propagate,
        )
        for name in names
    }
    stdout, stderr = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)
    log_config = deepcopy(uvicorn.config.LOGGING_CONFIG)
    log_config["disable_existing_loggers"] = False
    # 清空根 Handler，确保 configure_logging 的 basicConfig 真正建出绑定 StringIO 的 Handler
    for handler in list(root.handlers):
        root.removeHandler(handler)
    try:
        logging.config.dictConfig(log_config)
        configure_logging("INFO")
        yield stdout, stderr
    finally:
        for name, (handlers, level, filters, propagate) in saved.items():
            logger = logging.getLogger(name)
            for handler in logger.handlers:
                if handler not in handlers:
                    handler.close()
            logger.handlers = handlers
            logger.setLevel(level)
            logger.filters = filters
            logger.propagate = propagate
        for handler in root.handlers:
            if handler not in saved_root[0]:
                handler.close()
        root.handlers = saved_root[0]
        root.setLevel(saved_root[1])
        root.filters = saved_root[2]


def test_default_uvicorn_logging_attaches_filter_to_all_outlets(
    uvicorn_default_logging,
) -> None:
    for name in ("uvicorn.access", "uvicorn.error", "httpx", "httpcore"):
        logger = logging.getLogger(name)
        assert any(isinstance(item, RedactionFilter) for item in logger.filters), name
        for handler in logger.handlers:
            assert any(isinstance(item, RedactionFilter) for item in handler.filters), name
    # 应用子 logger（如 app.core.pipeline）靠根 Handler 过滤；pytest 自己也会往根上挂
    # 一个捕获 Handler，因此只要求根 Logger 与至少一个根 Handler 挂了同一过滤器。
    root = logging.getLogger()
    assert any(isinstance(item, RedactionFilter) for item in root.filters)
    assert any(
        isinstance(item, RedactionFilter) for handler in root.handlers for item in handler.filters
    )

    secrets = {
        "ACCESS_OUTLET": "ACCESS_OUTLET_SECRET",
        "ERROR_OUTLET": "ERROR_OUTLET_SECRET",
        "HTTPX_OUTLET": "HTTPX_OUTLET_SECRET",
        "HTTPCORE_OUTLET": "HTTPCORE_OUTLET_SECRET",
        "APP_OUTLET": "APP_OUTLET_SECRET",
    }
    # pytest 在 call 阶段会把根级别压到 NOTSET（等效 WARNING），这里显式放开 INFO。
    logging.getLogger().setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:1234",
        "GET",
        _nested_site_url(secrets["ACCESS_OUTLET"]) + "&limit=5",
        "1.1",
        200,
    )
    logging.getLogger("uvicorn.error").warning(
        "error url %s", f"https://h/p?token={secrets['ERROR_OUTLET']}&limit=5"
    )
    logging.getLogger("httpx").info(
        'HTTP Request: GET %s "HTTP/1.1 200 OK"',
        f"https://h/p?sign={secrets['HTTPX_OUTLET']}&limit=5",
    )
    logging.getLogger("httpcore").info(
        "connect %s", f"https://h/p?token={secrets['HTTPCORE_OUTLET']}&limit=5"
    )
    logging.getLogger("app.core.pipeline").info(
        "抓取 %s", f"https://h/p?sig={secrets['APP_OUTLET']}&limit=5"
    )
    stdout, stderr = uvicorn_default_logging
    output = stdout.getvalue() + stderr.getvalue()
    _assert_no_plaintext(output, tuple(secrets.values()))
    assert output.count("limit=5") == 5, output
    assert "REDACTED" in output


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_access_log_has_zero_plaintext_with_default_startup(tmp_path) -> None:
    """不传 --log-config、不加额外开关，默认启动即脱敏（真实 uvicorn 进程）。"""
    db_path = tmp_path / "access.db"
    database_url = f"sqlite:///{db_path}"
    upgrade_to_head(database_url)

    port = _free_port()
    log_path = tmp_path / "api.log"
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": database_url,
            "GEO_URL_SEAL_KEY": URL_SEAL_KEY,
            "CRAWLER_ALLOW_PRIVATE_HOSTS": "true",
            "AUTH_ENABLED": "false",
            "RATE_LIMIT_ENABLED": "false",
            "LOG_LEVEL": "INFO",
            "PYTHONUNBUFFERED": "1",
        }
    )
    log_file = log_path.open("w+", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=BACKEND_ROOT,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    base_url = f"http://127.0.0.1:{port}"

    def _log_text() -> str:
        return log_path.read_text(encoding="utf-8", errors="replace")

    try:
        deadline = time.time() + 40
        while time.time() < deadline:
            if process.poll() is not None:
                raise AssertionError(f"API 进程提前退出\n{_log_text()}")
            try:
                if httpx.get(f"{base_url}/api/v1/health/live", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        else:
            raise AssertionError(f"API 进程未在 40s 内就绪\n{_log_text()}")

        # 外层 token 与嵌套编码的 site_url 同时出现，覆盖全部 GET 查询参数
        request_line = (
            _nested_site_url(LEAK_TOKEN) + "&token=OUTER_TOKEN_SECRET&limit=5&keep=design"
        )
        response = httpx.get(f"{base_url}{request_line}", timeout=10)
        assert response.status_code == 200, response.text

        deadline = time.time() + 10
        lines: list[str] = []
        while time.time() < deadline:
            lines = [line for line in _log_text().splitlines() if "indexing/checks" in line]
            if lines:
                break
            time.sleep(0.2)
        assert lines, f"未捕获到访问日志\n{_log_text()}"

        access_line = lines[-1]
        _assert_no_plaintext(access_line, (LEAK_TOKEN, "OUTER_TOKEN_SECRET"))
        assert "limit=5" in access_line
        assert "keep=design" in access_line
        assert "%5BREDACTED%5D" in access_line
        assert '"GET /api/v1/indexing/checks?' in access_line
        assert "200 OK" in access_line
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        log_file.close()

    print("\n[访问日志证据] " + access_line.strip())


def test_settings_default_startup_does_not_require_extra_switches(monkeypatch) -> None:
    """默认配置下无需任何额外开关：脱敏由代码强制安装，不读取开关。"""
    monkeypatch.delenv("LOG_REDACTION_ENABLED", raising=False)
    settings = Settings(_env_file=None)
    assert not hasattr(settings, "log_redaction_enabled")
