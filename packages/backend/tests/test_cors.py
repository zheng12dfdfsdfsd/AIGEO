"""CORS 预检：改写审核/发布/删除等跨域变更方法不能被预检拦截。"""

from __future__ import annotations

ORIGIN = "http://localhost:5173"


def test_cors_preflight_allows_mutation_methods(client) -> None:
    for method in ("PATCH", "PUT", "DELETE"):
        response = client.options(
            "/api/v1/rewrites/example",
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "content-type,authorization",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == ORIGIN
        allow_methods = response.headers["access-control-allow-methods"].upper()
        assert method in allow_methods
        assert "OPTIONS" in allow_methods
        allow_headers = response.headers["access-control-allow-headers"].lower()
        assert "content-type" in allow_headers
        assert "authorization" in allow_headers


def test_cors_actual_patch_response_has_origin_header(client, sample_site: str) -> None:
    created = client.post(
        "/api/v1/rewrites",
        json={"source_type": "page", "page_url": f"{sample_site}/article"},
        headers={"Origin": ORIGIN},
    )
    assert created.status_code == 201
    rewrite_id = created.json()["id"]

    reviewed = client.patch(
        f"/api/v1/rewrites/{rewrite_id}",
        json={"status": "adopted"},
        headers={"Origin": ORIGIN},
    )
    assert reviewed.status_code == 200
    assert reviewed.headers["access-control-allow-origin"] == ORIGIN
