"""Gemini 专用适配器：Google Generative Language ``generateContent``。

与 OpenAI 协议差异：

- 鉴权走 ``x-goog-api-key`` 头（不把 Key 放进 URL，避免日志泄漏）；
- 请求体是 ``contents[].parts[].text`` + ``generationConfig``；
- 响应正文在 ``candidates[0].content.parts[].text``；
- 引用来自 ``citationMetadata.citationSources[].uri`` 与
  ``groundingMetadata.groundingChunks[].web.uri``。

超时、429/Retry-After、非法 JSON 与结构异常沿用 ``ChatPlatform.post_chat``
的统一口径，错误码与既有适配器一致。
"""

from __future__ import annotations

from app.geo.constants import AI_TEMPERATURE
from app.platforms.base import (
    CODE_EMPTY_ANSWER,
    CODE_MALFORMED,
    ChatPlatform,
    PlatformError,
)


class GeminiPlatform(ChatPlatform):
    name = "gemini"
    default_base_url = "https://generativelanguage.googleapis.com"
    supports_json_mode = True

    def _endpoint(self) -> str:
        return f"{self.base_url}/v1beta/models/{self.model}:generateContent"

    def _headers(self) -> dict[str, str]:
        return {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }

    def build_payload(self, messages: list[dict], *, json_mode: bool = False) -> dict:
        contents: list[dict] = []
        system_parts: list[str] = []
        for message in messages:
            role = str(message.get("role") or "user")
            text = str(message.get("content") or "")
            if role == "system":
                system_parts.append(text)
                continue
            contents.append(
                {
                    "role": "model" if role == "assistant" else "user",
                    "parts": [{"text": text}],
                }
            )
        generation: dict = {
            "temperature": AI_TEMPERATURE,
            "maxOutputTokens": self.max_tokens,
        }
        if json_mode:
            generation["responseMimeType"] = "application/json"
        payload: dict = {"contents": contents, "generationConfig": generation}
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n".join(system_parts)}]}
        return payload

    def _candidate(self, data: dict) -> dict:
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise PlatformError(
                f"{self.name} 响应缺少 candidates",
                code=CODE_MALFORMED,
                retryable=False,
            )
        first = candidates[0]
        if not isinstance(first, dict):
            raise PlatformError(
                f"{self.name} 响应 candidates[0] 不是对象",
                code=CODE_MALFORMED,
                retryable=False,
            )
        return first

    def _message_text(self, data: dict) -> str:
        candidate = self._candidate(data)
        content = candidate.get("content")
        if not isinstance(content, dict):
            raise PlatformError(
                f"{self.name} 响应缺少 content",
                code=CODE_MALFORMED,
                retryable=False,
            )
        parts = content.get("parts")
        if not isinstance(parts, list):
            raise PlatformError(
                f"{self.name} 响应缺少 content.parts",
                code=CODE_MALFORMED,
                retryable=False,
            )
        text = "".join(
            str(part.get("text") or "")
            for part in parts
            if isinstance(part, dict) and part.get("text")
        )
        if not text.strip():
            raise PlatformError(
                f"{self.name} 返回空回答",
                code=CODE_EMPTY_ANSWER,
                retryable=False,
            )
        return text

    def _extract_citations(self, data: dict) -> tuple[str, ...]:
        candidate = self._candidate(data)
        entries: list[str] = []
        metadata = candidate.get("citationMetadata")
        if isinstance(metadata, dict):
            sources = metadata.get("citationSources")
            if isinstance(sources, list):
                for item in sources:
                    if isinstance(item, dict) and isinstance(item.get("uri"), str):
                        entries.append(item["uri"])
        grounding = candidate.get("groundingMetadata")
        if isinstance(grounding, dict):
            chunks = grounding.get("groundingChunks")
            if isinstance(chunks, list):
                for item in chunks:
                    if not isinstance(item, dict):
                        continue
                    web = item.get("web")
                    if isinstance(web, dict) and isinstance(web.get("uri"), str):
                        entries.append(web["uri"])
        unique: list[str] = []
        for entry in entries:
            if entry and entry not in unique:
                unique.append(entry)
        return tuple(unique)

    def _response_model(self, data: dict) -> str | None:
        version = data.get("modelVersion")
        return version if isinstance(version, str) and version else self.model
