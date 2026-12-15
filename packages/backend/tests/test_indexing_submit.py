"""索引提交：引擎适配器、无凭据 409、逐条结果与历史。"""

from __future__ import annotations

from app.api.routes import indexing as indexing_routes
from app.config import get_settings
from app.indexing import engines


def _settings(monkeypatch, **overrides):
    settings = get_settings().model_copy(update=overrides)
    monkeypatch.setattr(indexing_routes, "get_settings", lambda: settings)
    return settings


def test_indexing_submit_without_credentials(client, sample_site: str) -> None:
    response = client.post(
        "/api/v1/indexing/submit",
        json={"urls": [f"{sample_site}/article"], "engine": "indexnow"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INDEXING_ENGINE_NOT_CONFIGURED"
    history = client.get("/api/v1/indexing/submissions")
    assert history.status_code == 200
    assert history.json()["total"] == 0


def test_indexing_invalid_engine(client, sample_site: str) -> None:
    response = client.post(
        "/api/v1/indexing/submit",
        json={"urls": [f"{sample_site}/article"], "engine": "bing"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_indexing_indexnow_success_and_history(
    client, monkeypatch, sample_site: str
) -> None:
    _settings(
        monkeypatch,
        indexnow_api_key="test-key",
        indexnow_endpoint=f"{sample_site}/indexnow",
    )
    response = client.post(
        "/api/v1/indexing/submit",
        json={
            "urls": [f"{sample_site}/article", f"{sample_site}/thin"],
            "engine": "indexnow",
            "site_url": f"{sample_site}/",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["submitted"] == 2
    assert body["failed"] == 0
    assert {item["status"] for item in body["items"]} == {"submitted"}

    history = client.get(
        "/api/v1/indexing/submissions", params={"engine": "indexnow"}
    )
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["engine"] == "indexnow"
    assert history.json()["items"][0]["submitted"] == 2


def test_indexing_partial_failure(client, monkeypatch, sample_site: str) -> None:
    _settings(
        monkeypatch,
        indexnow_api_key="test-key",
        indexnow_endpoint=f"{sample_site}/indexnow",
    )
    response = client.post(
        "/api/v1/indexing/submit",
        json={
            "urls": ["ftp://example.com/bad", f"{sample_site}/article"],
            "engine": "indexnow",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "partial"
    assert body["submitted"] == 1
    assert body["failed"] == 1
    assert body["items"][0]["error_code"] == "INVALID_URL"


def test_indexing_upstream_failure_marks_failed(
    client, monkeypatch, sample_site: str
) -> None:
    _settings(
        monkeypatch,
        indexnow_api_key="test-key",
        indexnow_endpoint=f"{sample_site}/error",
    )
    response = client.post(
        "/api/v1/indexing/submit",
        json={"urls": [f"{sample_site}/article"], "engine": "indexnow"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["items"][0]["http_status"] == 503
    assert body["items"][0]["error_code"] == "FETCH_HTTP_ERROR"


def test_indexing_baidu_and_google(client, monkeypatch, sample_site: str) -> None:
    _settings(
        monkeypatch,
        baidu_index_token="baidu-token",
        baidu_index_endpoint=f"{sample_site}/baidu",
    )
    baidu = client.post(
        "/api/v1/indexing/submit",
        json={
            "urls": [f"{sample_site}/article", f"{sample_site}/thin"],
            "engine": "baidu",
            "site_url": f"{sample_site}/",
        },
    )
    assert baidu.status_code == 200
    assert baidu.json()["status"] == "succeeded"

    _settings(
        monkeypatch,
        google_indexing_token="google-token",
        google_indexing_endpoint=f"{sample_site}/google",
    )
    google = client.post(
        "/api/v1/indexing/submit",
        json={"urls": [f"{sample_site}/article"], "engine": "google"},
    )
    assert google.status_code == 200
    assert google.json()["status"] == "succeeded"
    assert google.json()["submitted"] == 1


async def test_indexnow_key_location_uses_site_scheme(monkeypatch) -> None:
    captured: list[dict] = []

    class _FakeResponse:
        status_code = 200
        text = "OK"

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> bool:
            return False

        async def post(self, url: str, **kwargs):
            captured.append(kwargs["json"])
            return _FakeResponse()

    monkeypatch.setattr(engines.httpx, "AsyncClient", _FakeClient)
    settings = get_settings().model_copy(
        update={
            "indexnow_api_key": "key",
            "indexnow_endpoint": "https://api.indexnow.org/indexnow",
        }
    )
    items = await engines._indexnow(
        settings,
        ["http://plain.example/a", "https://secure.example/b"],
        None,
    )
    assert [item.status for item in items] == ["submitted", "submitted"]
    by_host = {item["host"]: item for item in captured}
    assert by_host["plain.example"]["keyLocation"] == "http://plain.example/key.txt"
    assert (
        by_host["secure.example"]["keyLocation"]
        == "https://secure.example/key.txt"
    )
