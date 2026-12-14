"""JSON-LD 生成与结构校验测试。"""

from __future__ import annotations

import json
from pathlib import Path

from app.indexing.jsonld import generate_jsonld, validate_jsonld

FIXTURES = Path(__file__).parent / "fixtures"
ARTICLE_HTML = (FIXTURES / "sample_article.html").read_text(encoding="utf-8")


def _script_payload(script: str) -> dict:
    body = script.split(">", 1)[1].rsplit("</script>", 1)[0]
    return json.loads(body)


def test_generate_all_types_from_crawled_article() -> None:
    blocks = generate_jsonld(
        ARTICLE_HTML, "https://example.com/article", site_name="正飞信息技术团队"
    )
    by_type = {block["type"]: block for block in blocks}
    assert set(by_type) == {"Article", "FAQPage", "Organization", "BreadcrumbList"}
    assert all(block["valid"] for block in blocks), {
        item["type"]: item["issues"] for item in blocks
    }

    article = by_type["Article"]
    assert article["data"]["headline"].startswith("GEO 内容优化")
    assert article["data"]["publisher"]["name"] == "正飞信息技术团队"
    assert _script_payload(article["script"]) == article["data"]

    faq = by_type["FAQPage"]["data"]["mainEntity"]
    assert len(faq) == 3
    assert faq[0]["name"].startswith("只有小站点")
    assert faq[0]["acceptedAnswer"]["text"].startswith("需要")

    breadcrumb = by_type["BreadcrumbList"]["data"]["itemListElement"]
    assert breadcrumb[0]["name"] == "正飞信息技术团队"
    assert breadcrumb[-1]["item"] == "https://example.com/article"

    organization = by_type["Organization"]["data"]
    assert organization["url"] == "https://example.com/"
    assert organization["name"] == "正飞信息技术团队"


def test_faq_without_content_is_reported_invalid() -> None:
    html = "<html><head><title>无问答</title></head><body><p>正文</p></body></html>"
    blocks = generate_jsonld(html, "https://example.com/page", types=["FAQPage"])
    assert blocks[0]["valid"] is False
    assert any("未识别到 FAQ" in issue for issue in blocks[0]["issues"])


def test_faq_details_block_is_extracted() -> None:
    html = """<html><head><title>FAQ</title></head><body><main>
    <details><summary>支持哪些平台？</summary><p>支持 Perplexity 与 Kimi。</p></details>
    </main></body></html>"""
    block = generate_jsonld(
        html, "https://example.com/faq", types=["FAQPage"]
    )[0]
    assert block["valid"] is True, block["issues"]
    assert block["data"]["mainEntity"][0]["name"] == "支持哪些平台？"
    assert block["data"]["mainEntity"][0]["acceptedAnswer"]["text"] == "支持 Perplexity 与 Kimi。"


def test_validate_jsonld_reports_missing_and_wrong_types() -> None:
    issues = validate_jsonld({"@context": "https://schema.org", "@type": "Article"}, "Article")
    assert any("headline" in issue for issue in issues)
    assert any("author" in issue for issue in issues)
    assert any("publisher" in issue for issue in issues)

    bad_faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": "", "acceptedAnswer": {"text": 1}}],
    }
    issues = validate_jsonld(bad_faq, "FAQPage")
    assert any("name" in issue for issue in issues)
    assert any("acceptedAnswer.text" in issue for issue in issues)

    bad_breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": "1", "name": "首页", "item": "ftp://x"}
        ],
    }
    issues = validate_jsonld(bad_breadcrumb, "BreadcrumbList")
    assert any("position" in issue for issue in issues)
    assert any("item" in issue for issue in issues)


def test_jsonld_api_generates_copyable_scripts(client, sample_site: str) -> None:
    response = client.post(
        "/api/v1/indexing/json-ld",
        json={"url": f"{sample_site}/article", "site_name": "示例站点"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["url"].endswith("/article")
    blocks = {item["type"]: item for item in body["blocks"]}
    assert set(blocks) == {"Article", "FAQPage", "Organization", "BreadcrumbList"}
    for block in blocks.values():
        assert block["valid"] is True, block["issues"]
        assert block["script"].startswith('<script type="application/ld+json">')
        parsed = _script_payload(block["script"])
        assert parsed["@type"] == block["type"]


def test_jsonld_api_rejects_invalid_and_non_html(client, sample_site: str) -> None:
    invalid = client.post("/api/v1/indexing/json-ld", json={"url": "ftp://example.com/a"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_URL"

    binary = client.post(
        "/api/v1/indexing/json-ld", json={"url": f"{sample_site}/binary"}
    )
    assert binary.status_code == 422
    assert binary.json()["error"]["code"] == "UNSUPPORTED_CONTENT_TYPE"

    empty_types = client.post(
        "/api/v1/indexing/json-ld",
        json={"url": f"{sample_site}/article", "types": []},
    )
    assert empty_types.status_code == 422
    assert empty_types.json()["error"]["code"] == "VALIDATION_ERROR"
