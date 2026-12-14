"""URL 规范化测试。"""

import pytest

from app.core.urls import normalize_url
from app.crawler.errors import InvalidUrlError


def test_adds_https_scheme_and_path() -> None:
    result = normalize_url("example.com")
    assert result.url == "https://example.com/"
    assert result.host == "example.com"


def test_removes_fragment_and_default_port() -> None:
    result = normalize_url("HTTPS://Example.com:443/a?b=1#part")
    assert result.url == "https://example.com/a?b=1"


def test_keeps_non_default_port() -> None:
    result = normalize_url("http://example.com:8080/x")
    assert result.url == "http://example.com:8080/x"


@pytest.mark.parametrize(
    "value",
    ["ftp://example.com/a", "http://user:pass@example.com/", "http:///path", "not a url"],
)
def test_rejects_invalid_urls(value: str) -> None:
    with pytest.raises(InvalidUrlError):
        normalize_url(value)
