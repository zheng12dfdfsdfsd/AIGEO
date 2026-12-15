"""鉴权与入站限流测试。"""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app


def _client(**overrides) -> TestClient:
    settings = Settings(**overrides)
    return TestClient(create_app(settings))


def test_auth_rejects_missing_or_wrong_token() -> None:
    client = _client(auth_enabled=True, api_token="secret", rate_limit_enabled=False)

    unauthorized = client.get("/api/v1/meta/capabilities")
    assert unauthorized.status_code == 401
    assert unauthorized.json()["error"]["code"] == "UNAUTHORIZED"
    assert unauthorized.headers["www-authenticate"] == "Bearer"

    wrong = client.get(
        "/api/v1/meta/capabilities", headers={"Authorization": "Bearer wrong"}
    )
    assert wrong.status_code == 401


def test_auth_accepts_bearer_and_api_token_header() -> None:
    client = _client(auth_enabled=True, api_token="secret", rate_limit_enabled=False)

    bearer = client.get(
        "/api/v1/meta/capabilities", headers={"Authorization": "Bearer secret"}
    )
    assert bearer.status_code == 200

    header = client.get(
        "/api/v1/meta/capabilities", headers={"X-API-Token": "secret"}
    )
    assert header.status_code == 200


def test_health_probes_stay_public_when_auth_enabled() -> None:
    client = _client(auth_enabled=True, api_token="secret", rate_limit_enabled=False)
    assert client.get("/api/v1/health/live").status_code == 200


def test_auth_enabled_requires_token_config() -> None:
    with pytest.raises(ValidationError):
        Settings(auth_enabled=True, api_token="", rate_limit_enabled=False)


def test_rate_limit_returns_429_with_retry_after() -> None:
    client = _client(
        auth_enabled=False,
        rate_limit_enabled=True,
        rate_limit_requests=2,
        rate_limit_window_seconds=60,
    )
    assert client.get("/api/v1/meta/capabilities").status_code == 200
    assert client.get("/api/v1/meta/capabilities").status_code == 200

    limited = client.get("/api/v1/meta/capabilities")
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert int(limited.headers["retry-after"]) >= 1


def test_rate_limit_skips_health_probes() -> None:
    client = _client(
        auth_enabled=False,
        rate_limit_enabled=True,
        rate_limit_requests=1,
        rate_limit_window_seconds=60,
    )
    for _ in range(3):
        assert client.get("/api/v1/health/live").status_code == 200
    assert client.get("/api/v1/meta/capabilities").status_code == 200
    assert client.get("/api/v1/meta/capabilities").status_code == 429
