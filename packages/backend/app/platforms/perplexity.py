"""Perplexity 平台：OpenAI 兼容协议，额外返回引用列表（citations）。

引用是 PWC 计算的关键输入，因此这里把 ``citations`` 与新版 ``search_results``
两种字段统一归一化为 URL 字符串元组。
"""

from __future__ import annotations

from app.platforms.base import ChatPlatform


class PerplexityPlatform(ChatPlatform):
    name = "perplexity"
    default_base_url = "https://api.perplexity.ai"

    def _extract_citations(self, data: dict) -> tuple[str, ...]:
        citations: list[str] = []
        raw = data.get("citations")
        if isinstance(raw, list):
            citations.extend(item for item in raw if isinstance(item, str))
        results = data.get("search_results")
        if isinstance(results, list):
            for item in results:
                if isinstance(item, dict) and isinstance(item.get("url"), str):
                    citations.append(item["url"])
        unique: list[str] = []
        for item in citations:
            if item and item not in unique:
                unique.append(item)
        return tuple(unique)
