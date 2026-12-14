"""OpenAI 兼容接口适配器（可对接任意兼容 /chat/completions 的服务）。

未配置 AI_API_KEY / AI_BASE_URL / AI_MODEL 时不会启用，由 registry 回退到本地规则。
"""

from __future__ import annotations

import json
import logging

import httpx

from app.ai.base import AiAssessment, AiProvider
from app.config import Settings
from app.geo.features import ContentFeatures

logger = logging.getLogger(__name__)

_DIMENSIONS = ("authority", "data_structure", "semantic", "citation")
_MAX_EXCERPT_CHARS = 6000


class AiProviderError(Exception):
    pass


class OpenAICompatibleProvider(AiProvider):
    name = "openai_compatible"
    mode = "external"

    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.ai_base_url.rstrip("/")
        self._api_key = settings.ai_api_key
        self._timeout = settings.ai_timeout_seconds
        self.model = settings.ai_model

    async def assess(self, features: ContentFeatures, excerpt: str) -> AiAssessment:
        prompt = self._build_prompt(features, excerpt)
        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": "你是 GEO 内容评分专家，只输出 JSON，不要输出其他文本。",
                },
                {"role": "user", "content": prompt},
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self._timeout)) as client:
                response = await client.post(
                    f"{self._base_url}/chat/completions", json=payload, headers=headers
                )
                response.raise_for_status()
                data = response.json()
            content = data["choices"][0]["message"]["content"]
            parsed = self._parse_json(content)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise AiProviderError(f"AI 评分调用失败：{exc}") from exc

        score = parsed.get("score")
        if not isinstance(score, int) or not 0 <= score <= 100:
            raise AiProviderError("AI 返回的 score 不是 0-100 的整数")

        dimensions: dict[str, int] = {}
        raw_dimensions = parsed.get("dimensions")
        if isinstance(raw_dimensions, dict):
            for key in _DIMENSIONS:
                value = raw_dimensions.get(key)
                if isinstance(value, int) and 0 <= value <= 25:
                    dimensions[key] = value

        summary = parsed.get("summary")
        return AiAssessment(
            provider=self.name,
            mode=self.mode,
            model=self.model,
            score=score,
            dimensions=dimensions,
            summary=summary if isinstance(summary, str) else None,
        )

    @staticmethod
    def _parse_json(content: str) -> dict:
        text = (content or "").strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lstrip().startswith("json"):
                text = text.lstrip()[4:]
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("响应中没有 JSON 对象")
        parsed = json.loads(text[start : end + 1])
        if not isinstance(parsed, dict):
            raise ValueError("响应 JSON 不是对象")
        return parsed

    @staticmethod
    def _build_prompt(features: ContentFeatures, excerpt: str) -> str:
        return (
            "## 程序化分析（已计算，勿重复）\n"
            f"字数: {features.word_count}, H2: {features.h2_count}, H3: {features.h3_count}, "
            f"列表: {features.list_count}, 外链: {features.external_link_count}, "
            f"FAQ: {features.faq_count}, DAF: {features.has_daf}, "
            f"统计: {features.has_stats}, 引用: {features.has_citation}\n\n"
            "## 评分维度（各 0-25 分）\n"
            "1. authority 权威性：是否引用行业报告、论文、政府数据、权威机构观点\n"
            "2. data_structure 数据结构化：标题层级、编号列表、信息可结构化提取程度\n"
            "3. semantic 语义完整性：是否覆盖定义→原因→方法→案例→趋势\n"
            "4. citation 引用可行性：首段质量、段落长度、实体标注清晰度\n\n"
            "## 输出格式\n"
            '{"score": 0-100 的整数, "dimensions": {"authority": 0-25, "data_structure": 0-25, '
            '"semantic": 0-25, "citation": 0-25}, "summary": "不超过 120 字的中文结论"}\n\n'
            "## 待评分内容\n"
            f"{excerpt[:_MAX_EXCERPT_CHARS]}"
        )
