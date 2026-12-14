"""JSON-LD 生成与结构校验。

生成 Article / FAQPage / Organization / BreadcrumbList 四类结构，并输出可直接
粘贴的 ``<script type="application/ld+json">`` 片段。校验只看结构：JSON 可解析、
``@context``/``@type`` 正确、必填字段齐全且类型正确；字段值是否「好看」不在此处判断。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

from app.geo.text import normalize_whitespace

JSONLD_CONTEXT = "https://schema.org"
JSONLD_TYPES: tuple[str, ...] = ("Article", "FAQPage", "Organization", "BreadcrumbList")
MAX_FAQ_ITEMS = 10

_QUESTION_RE = re.compile(r"^\s*(?:问|Q|Question)\s*[：:]\s*(.+)$", re.IGNORECASE)
_ANSWER_RE = re.compile(r"^\s*(?:答|A|Answer)\s*[：:]\s*(.+)$", re.IGNORECASE)
_SOCIAL_HOSTS = (
    "twitter.com",
    "x.com",
    "linkedin.com",
    "facebook.com",
    "github.com",
    "youtube.com",
    "weibo.com",
    "zhihu.com",
)


@dataclass
class JsonLdSource:
    url: str
    site_name: str
    title: str
    description: str
    canonical: str
    image: str
    logo: str
    author: str
    published_at: str
    lang: str
    faq: list[tuple[str, str]] = field(default_factory=list)
    social_links: list[str] = field(default_factory=list)


def _meta(soup: BeautifulSoup, *, name: str | None = None, prop: str | None = None) -> str:
    if name:
        tag = soup.find("meta", attrs={"name": name})
    else:
        tag = soup.find("meta", attrs={"property": prop})
    if tag and tag.get("content"):
        return normalize_whitespace(str(tag["content"]))
    return ""


def _first_text(soup: BeautifulSoup, tag_name: str) -> str:
    tag = soup.find(tag_name)
    return normalize_whitespace(tag.get_text()) if tag else ""


def _absolute(base_url: str, value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    return urljoin(base_url, value)


def _is_social(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return any(host == item or host.endswith(f".{item}") for item in _SOCIAL_HOSTS)


def _extract_faq(soup: BeautifulSoup) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(question: str, answer: str) -> None:
        question = normalize_whitespace(question).strip()
        answer = normalize_whitespace(answer).strip()
        if not question or not answer or question in seen:
            return
        if len(pairs) >= MAX_FAQ_ITEMS:
            return
        seen.add(question)
        pairs.append((question, answer))

    for details in soup.find_all("details"):
        summary = details.find("summary")
        if summary is None:
            continue
        clone = BeautifulSoup(str(details), "html.parser")
        clone_summary = clone.find("summary")
        if clone_summary is not None:
            clone_summary.decompose()
        add(summary.get_text(), clone.get_text())

    paragraphs = [normalize_whitespace(tag.get_text()) for tag in soup.find_all("p")]
    paragraphs = [item for item in paragraphs if item]
    for index, text in enumerate(paragraphs):
        question_match = _QUESTION_RE.match(text)
        if question_match is None or index + 1 >= len(paragraphs):
            continue
        answer_match = _ANSWER_RE.match(paragraphs[index + 1])
        if answer_match is None:
            continue
        add(question_match.group(1), answer_match.group(1))

    headings = [tag for tag in soup.find_all(["h2", "h3", "h4"])]
    for heading in headings:
        question = normalize_whitespace(heading.get_text())
        if not question.endswith(("?", "？")):
            continue
        answers: list[str] = []
        for sibling in heading.next_siblings:
            name = getattr(sibling, "name", None)
            if name in {"h1", "h2", "h3", "h4"}:
                break
            if name == "p":
                text = normalize_whitespace(sibling.get_text())
                if text:
                    answers.append(text)
        if answers:
            add(question, " ".join(answers))
    return pairs


def extract_source(html: str, base_url: str, *, site_name: str = "") -> JsonLdSource:
    soup = BeautifulSoup(html, "html.parser")
    canonical_tag = soup.find("link", attrs={"rel": lambda value: value and "canonical" in value})
    canonical = ""
    if canonical_tag and canonical_tag.get("href"):
        canonical = _absolute(base_url, str(canonical_tag["href"]))
    if not canonical:
        canonical = base_url

    title = _meta(soup, prop="og:title") or _first_text(soup, "title") or _first_text(soup, "h1")
    description = _meta(soup, name="description") or _meta(soup, prop="og:description")
    image = _meta(soup, prop="og:image") or _meta(soup, name="twitter:image")
    if not image:
        img = soup.find("img", src=True)
        if img:
            image = _absolute(base_url, str(img["src"]))
    logo = _meta(soup, prop="og:logo") or ""
    icon = soup.find("link", attrs={"rel": lambda value: value and "icon" in value})
    if not logo and icon and icon.get("href"):
        logo = _absolute(base_url, str(icon["href"]))
    if not logo:
        logo = image

    author = _meta(soup, name="author") or _meta(soup, prop="article:author")
    published_at = (
        _meta(soup, prop="article:published_time")
        or _meta(soup, name="date")
        or _meta(soup, prop="og:updated_time")
    )
    resolved_site = _meta(soup, prop="og:site_name") or site_name.strip()
    if not resolved_site:
        resolved_site = urlsplit(base_url).hostname or base_url

    social: list[str] = []
    for tag in soup.find_all("a", href=True):
        absolute = _absolute(base_url, str(tag["href"]))
        if absolute and _is_social(absolute) and absolute not in social:
            social.append(absolute)

    lang = ""
    if soup.html and soup.html.get("lang"):
        lang = str(soup.html["lang"]).strip()

    return JsonLdSource(
        url=base_url,
        site_name=resolved_site,
        title=title,
        description=description,
        canonical=canonical,
        image=image,
        logo=logo,
        author=author,
        published_at=published_at,
        lang=lang,
        faq=_extract_faq(soup),
        social_links=social[:10],
    )


def _organization(source: JsonLdSource, *, name: str | None = None) -> dict:
    payload: dict = {
        "@type": "Organization",
        "name": name or source.site_name,
        "url": f"{urlsplit(source.canonical).scheme}://{urlsplit(source.canonical).netloc}/",
    }
    if source.description:
        payload["description"] = source.description
    if source.logo:
        payload["logo"] = {"@type": "ImageObject", "url": source.logo}
    if source.social_links:
        payload["sameAs"] = list(source.social_links)
    return payload


def _breadcrumb_items(source: JsonLdSource) -> list[dict]:
    parts = urlsplit(source.canonical)
    origin = f"{parts.scheme}://{parts.netloc}"
    home_name = source.site_name or parts.hostname or "首页"
    items = [{"@type": "ListItem", "position": 1, "name": home_name, "item": f"{origin}/"}]
    segments = [segment for segment in parts.path.split("/") if segment]
    path = ""
    for index, segment in enumerate(segments):
        path += f"/{segment}"
        name = unquote(segment).replace("-", " ").replace("_", " ").strip() or segment
        if index == len(segments) - 1 and source.title:
            name = source.title
        items.append(
            {
                "@type": "ListItem",
                "position": len(items) + 1,
                "name": name,
                "item": f"{origin}{path}",
            }
        )
    return items


def _article(source: JsonLdSource) -> dict:
    payload: dict = {
        "@context": JSONLD_CONTEXT,
        "@type": "Article",
        "headline": source.title or source.canonical,
        "mainEntityOfPage": {"@type": "WebPage", "@id": source.canonical},
        "url": source.canonical,
        "author": _organization(source, name=source.author or source.site_name),
        "publisher": _organization(source),
    }
    if source.description:
        payload["description"] = source.description
    if source.image:
        payload["image"] = [source.image]
    if source.published_at:
        payload["datePublished"] = source.published_at
        payload["dateModified"] = source.published_at
    if source.lang:
        payload["inLanguage"] = source.lang
    return payload


def _faq_page(source: JsonLdSource) -> dict:
    return {
        "@context": JSONLD_CONTEXT,
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": question,
                "acceptedAnswer": {"@type": "Answer", "text": answer},
            }
            for question, answer in source.faq
        ],
    }


def _breadcrumb_list(source: JsonLdSource) -> dict:
    return {
        "@context": JSONLD_CONTEXT,
        "@type": "BreadcrumbList",
        "itemListElement": _breadcrumb_items(source),
    }


_BUILDERS = {
    "Article": _article,
    "FAQPage": _faq_page,
    "Organization": lambda source: {
        "@context": JSONLD_CONTEXT,
        **_organization(source),
    },
    "BreadcrumbList": _breadcrumb_list,
}


def _non_empty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _organization_valid(value: object) -> bool:
    return isinstance(value, dict) and _non_empty_string(value.get("name"))


def validate_jsonld(data: object, expected_type: str) -> list[str]:
    if not isinstance(data, dict):
        return ["JSON-LD 根节点必须是对象"]
    issues: list[str] = []
    if data.get("@context") != JSONLD_CONTEXT:
        issues.append(f"@context 必须是 {JSONLD_CONTEXT}")
    type_value = data.get("@type")
    types = type_value if isinstance(type_value, list) else [type_value]
    if expected_type not in types:
        issues.append(f"@type 必须是 {expected_type}")

    if expected_type == "Article":
        if not _non_empty_string(data.get("headline")):
            issues.append("Article.headline 必须是非空字符串")
        if not _organization_valid(data.get("author")):
            issues.append("Article.author 必须是含 name 的对象")
        if not _organization_valid(data.get("publisher")):
            issues.append("Article.publisher 必须是含 name 的对象")
        main = data.get("mainEntityOfPage")
        if isinstance(main, dict):
            if not _non_empty_string(main.get("@id")):
                issues.append("Article.mainEntityOfPage.@id 必须是非空字符串")
        elif not _non_empty_string(main):
            issues.append("Article.mainEntityOfPage 必须是对象或 URL 字符串")
        if not _non_empty_string(data.get("url")):
            issues.append("Article.url 必须是非空字符串")
        if "datePublished" in data and not _non_empty_string(data.get("datePublished")):
            issues.append("Article.datePublished 必须是非空字符串")
    elif expected_type == "FAQPage":
        entries = data.get("mainEntity")
        if not isinstance(entries, list) or not entries:
            issues.append("FAQPage.mainEntity 必须是非空数组")
        else:
            for index, entry in enumerate(entries, start=1):
                if not isinstance(entry, dict) or entry.get("@type") != "Question":
                    issues.append(f"FAQPage.mainEntity[{index}] 必须是 Question 对象")
                    continue
                if not _non_empty_string(entry.get("name")):
                    issues.append(f"FAQPage.mainEntity[{index}].name 必须是非空字符串")
                answer = entry.get("acceptedAnswer")
                if not isinstance(answer, dict) or not _non_empty_string(answer.get("text")):
                    issues.append(
                        f"FAQPage.mainEntity[{index}].acceptedAnswer.text 必须是非空字符串"
                    )
    elif expected_type == "Organization":
        if not _non_empty_string(data.get("name")):
            issues.append("Organization.name 必须是非空字符串")
        if not _non_empty_string(data.get("url")):
            issues.append("Organization.url 必须是非空字符串")
        elif not data["url"].startswith(("http://", "https://")):
            issues.append("Organization.url 必须是 http(s) 地址")
    elif expected_type == "BreadcrumbList":
        entries = data.get("itemListElement")
        if not isinstance(entries, list) or not entries:
            issues.append("BreadcrumbList.itemListElement 必须是非空数组")
        else:
            for index, entry in enumerate(entries, start=1):
                if not isinstance(entry, dict) or entry.get("@type") != "ListItem":
                    issues.append(f"BreadcrumbList.itemListElement[{index}] 必须是 ListItem")
                    continue
                position = entry.get("position")
                if not isinstance(position, int) or isinstance(position, bool):
                    issues.append(
                        f"BreadcrumbList.itemListElement[{index}].position 必须是整数"
                    )
                elif position != index:
                    issues.append(
                        f"BreadcrumbList.itemListElement[{index}].position 必须从 1 连续递增"
                    )
                if not _non_empty_string(entry.get("name")):
                    issues.append(
                        f"BreadcrumbList.itemListElement[{index}].name 必须是非空字符串"
                    )
                item = entry.get("item")
                if not _non_empty_string(item) or not item.startswith(("http://", "https://")):
                    issues.append(
                        f"BreadcrumbList.itemListElement[{index}].item 必须是 http(s) 地址"
                    )
    else:
        issues.append(f"不支持的 JSON-LD 类型：{expected_type}")
    return issues


def render_script(data: dict) -> str:
    body = json.dumps(data, ensure_ascii=False, indent=2)
    return f'<script type="application/ld+json">\n{body}\n</script>'


def build_jsonld_blocks(
    source: JsonLdSource, types: list[str] | None = None
) -> list[dict]:
    selected = types or list(JSONLD_TYPES)
    blocks: list[dict] = []
    for type_name in selected:
        builder = _BUILDERS.get(type_name)
        if builder is None:
            continue
        data = builder(source)
        issues = validate_jsonld(data, type_name)
        if type_name == "FAQPage" and not source.faq:
            issues.insert(0, "页面未识别到 FAQ（问/答段落、details 或问句标题），请先补充问答内容")
        blocks.append(
            {
                "type": type_name,
                "data": data,
                "script": render_script(data),
                "valid": not issues,
                "issues": issues,
            }
        )
    return blocks


def generate_jsonld(
    html: str,
    url: str,
    *,
    types: list[str] | None = None,
    site_name: str = "",
) -> list[dict]:
    return build_jsonld_blocks(extract_source(html, url, site_name=site_name), types)
