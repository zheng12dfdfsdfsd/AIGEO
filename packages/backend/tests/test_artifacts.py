"""静态产物包：生成、版本、manifest sha256、zip 校验与防穿越。"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import uuid
import zipfile

from app.artifacts.models import StaticArtifact
from app.artifacts.service import manifest_self_sha256
from app.config import get_settings
from app.core.queue import claim_next_site_crawl
from app.db.session import session_scope
from app.sites.crawler import SiteCrawlRunner


def _crawl(client, site_id: str) -> None:
    created = client.post(
        f"/api/v1/sites/{site_id}/crawl",
        json={"max_depth": 1, "max_urls": 20, "rate_limit_per_host": 20},
    )
    assert created.status_code == 202, created.text
    crawl_id = created.json()["id"]
    with session_scope() as session:
        assert claim_next_site_crawl(session) == crawl_id
    asyncio.run(SiteCrawlRunner(get_settings()).execute(crawl_id))


def _site_with_pages(client, domain: str) -> str:
    site = client.post("/api/v1/sites", json={"name": "产物样例", "domain": domain})
    assert site.status_code == 201, site.text
    site_id = site.json()["id"]
    _crawl(client, site_id)
    return site_id


def test_static_generate_manifest_sha256_and_zip(client, sample_site: str) -> None:
    site_id = _site_with_pages(client, sample_site)
    response = client.post(f"/api/v1/sites/{site_id}/static-generate")
    assert response.status_code == 202, response.text
    body = response.json()
    artifact_id = body["artifact_id"]
    assert response.headers["Location"] == f"/api/v1/artifacts/{artifact_id}"

    detail = client.get(f"/api/v1/artifacts/{artifact_id}")
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["status"] == "ready"
    assert payload["version"] == 1
    assert payload["file_count"] == len(payload["files"])
    assert payload["source_page_count"] >= 2
    paths = {item["path"] for item in payload["files"]}
    assert {"llms.txt", "robots.txt", "sitemap.xml", "manifest.json"} <= paths
    assert any(path.endswith(".md") for path in paths)
    assert any(path.endswith(".jsonld") for path in paths)
    assert payload["manifest"]["version"] == 1
    assert payload["manifest"]["files"]
    for item in payload["files"]:
        assert len(item["sha256"]) == 64
        assert item["size"] > 0

    listing = client.get(f"/api/v1/sites/{site_id}/artifacts")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == artifact_id

    download = client.get(f"/api/v1/artifacts/{artifact_id}/download")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    assert f'site-{site_id}-v1.zip' in download.headers["content-disposition"]
    assert download.headers["x-artifact-sha256"] == hashlib.sha256(
        download.content
    ).hexdigest()

    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        names = set(archive.namelist())
        assert paths <= names
        manifest = payload["manifest"]
        assert manifest == json.loads(archive.read("manifest.json"))
        self_entries = [
            item for item in manifest["files"] if item.get("self_reference")
        ]
        assert len(self_entries) == 1
        self_entry = self_entries[0]
        assert self_entry["path"] == "manifest.json"
        for item in payload["files"]:
            content = archive.read(item["path"])
            assert len(content) == item["size"]
            if item["path"] == "manifest.json":
                # 自身条目按 self-reference 口径复算，而不是文件字节摘要。
                assert hashlib.sha256(content).hexdigest() != item["sha256"]
                assert (
                    manifest_self_sha256(json.loads(content)) == item["sha256"]
                )
            else:
                assert hashlib.sha256(content).hexdigest() == item["sha256"]
        assert manifest["skipped_pages"] == []


def test_static_generate_keeps_versions_and_diff(client, sample_site: str) -> None:
    site_id = _site_with_pages(client, sample_site)
    first = client.post(f"/api/v1/sites/{site_id}/static-generate").json()
    second = client.post(f"/api/v1/sites/{site_id}/static-generate")
    assert second.status_code == 202, second.text
    second_body = second.json()
    detail = client.get(f"/api/v1/artifacts/{second_body['artifact_id']}").json()

    assert detail["version"] == 2
    assert detail["previous_artifact_id"] == first["artifact_id"]
    diff = detail["diff_summary"]
    assert diff["added"] == 0
    assert diff["removed"] == 0
    # manifest.json 含生成时间，重生成必然变化；页面与聚合文件不变。
    assert diff["changed"] == 1
    assert diff["unchanged"] == detail["file_count"] - 1

    listing = client.get(f"/api/v1/sites/{site_id}/artifacts", params={"limit": 10})
    versions = [item["version"] for item in listing.json()["items"]]
    assert versions == [2, 1]


def test_static_generate_requires_pages(client) -> None:
    site = client.post(
        "/api/v1/sites", json={"name": "空站点", "domain": "empty.example"}
    ).json()
    response = client.post(f"/api/v1/sites/{site['id']}/static-generate")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "STATIC_GENERATION_FAILED"
    assert client.post("/api/v1/sites/missing/static-generate").status_code == 404


def test_static_generate_rejects_concurrent_task(client, sample_site: str) -> None:
    site_id = _site_with_pages(client, sample_site)
    with session_scope() as session:
        session.add(
            StaticArtifact(
                id=str(uuid.uuid4()),
                site_id=site_id,
                status="queued",
                version=99,
                files=[],
            )
        )
    response = client.post(f"/api/v1/sites/{site_id}/static-generate")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "STATIC_GENERATION_FAILED"


def test_artifact_download_rejects_not_ready_and_traversal(
    client, sample_site: str
) -> None:
    site_id = _site_with_pages(client, sample_site)
    not_ready_id = str(uuid.uuid4())
    traversal_id = str(uuid.uuid4())
    with session_scope() as session:
        session.add(
            StaticArtifact(
                id=not_ready_id,
                site_id=site_id,
                status="queued",
                version=90,
                files=[],
            )
        )
        session.add(
            StaticArtifact(
                id=traversal_id,
                site_id=site_id,
                status="ready",
                version=91,
                files=[
                    {
                        "path": "../escape.txt",
                        "kind": "markdown",
                        "sha256": "0" * 64,
                        "size": 1,
                        "source_url": None,
                    }
                ],
            )
        )

    not_ready = client.get(f"/api/v1/artifacts/{not_ready_id}/download")
    assert not_ready.status_code == 409
    assert not_ready.json()["error"]["code"] == "ARTIFACT_NOT_READY"

    traversal = client.get(f"/api/v1/artifacts/{traversal_id}/download")
    assert traversal.status_code == 409
    assert traversal.json()["error"]["code"] == "ARTIFACT_NOT_READY"

    missing = client.get("/api/v1/artifacts/missing/download")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "ARTIFACT_NOT_FOUND"
    assert client.get("/api/v1/artifacts/missing").status_code == 404
