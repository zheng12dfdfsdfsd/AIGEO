"""收录文件打包下载：zip 内容、manifest sha256、参数校验与脱敏。"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile


def test_indexing_artifacts_download_default_files(client, sample_site: str) -> None:
    response = client.get(
        "/api/v1/indexing/artifacts/download",
        params={"site_url": f"{sample_site}/article"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "indexing-artifacts.zip" in response.headers["content-disposition"]
    assert response.headers["x-artifact-sha256"] == hashlib.sha256(
        response.content
    ).hexdigest()

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        assert names == {"llms.txt", "sitemap.xml", "robots.txt", "manifest.json"}
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["site_url"].endswith("/article")
        by_name = {item["filename"]: item for item in manifest["files"]}
        assert set(by_name) == {"llms.txt", "sitemap.xml", "robots.txt"}
        for filename, item in by_name.items():
            content = archive.read(filename).decode("utf-8")
            assert content == item["content"]
            assert hashlib.sha256(content.encode("utf-8")).hexdigest() == item["sha256"]


def test_indexing_artifacts_download_selected_files_and_validation(
    client, sample_site: str
) -> None:
    only_llms = client.get(
        "/api/v1/indexing/artifacts/download",
        params={"site_url": sample_site, "files": "llms"},
    )
    assert only_llms.status_code == 200
    with zipfile.ZipFile(io.BytesIO(only_llms.content)) as archive:
        assert set(archive.namelist()) == {"llms.txt", "manifest.json"}

    invalid = client.get(
        "/api/v1/indexing/artifacts/download",
        params={"site_url": sample_site, "files": "llms,nope"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_url = client.get(
        "/api/v1/indexing/artifacts/download", params={"site_url": "ftp://x"}
    )
    assert bad_url.status_code == 422
    assert bad_url.json()["error"]["code"] == "INVALID_URL"


def test_indexing_artifacts_does_not_echo_signed_query(client, sample_site: str) -> None:
    response = client.get(
        "/api/v1/indexing/artifacts/download",
        params={"site_url": f"{sample_site}/article?sig=TOP_SECRET"},
    )
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        for name in archive.namelist():
            assert b"TOP_SECRET" not in archive.read(name)
        manifest = json.loads(archive.read("manifest.json"))
        assert "[REDACTED]" in manifest["site_url"]
