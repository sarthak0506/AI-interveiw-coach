import asyncio
import logging
from abc import ABC, abstractmethod

import httpx

from app.config import settings

logger = logging.getLogger(__name__)
TRANSIENT_HTTP_STATUSES = {500, 502, 503, 504}


async def _post_gemini_with_retry(client, url: str, headers: dict, payload: dict) -> httpx.Response:
    """Retry one short-lived transport or server failure without delaying normal calls."""
    for attempt in range(2):
        try:
            response = await client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.NetworkError) as error:
            if attempt:
                raise
            logger.warning("Gemini request had a transient %s; retrying once", type(error).__name__)
        else:
            if response.status_code not in TRANSIENT_HTTP_STATUSES or attempt:
                response.raise_for_status()
                return response
            logger.warning("Gemini returned HTTP %s; retrying once", response.status_code)
        await asyncio.sleep(0.35)
    raise RuntimeError("Gemini retry loop ended unexpectedly")


class BaseLLM(ABC):
    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        conversation_history: list[dict],
        response_format: str = "text",
    ) -> str:
        raise NotImplementedError


class GroqLLM(BaseLLM):
    API_URL = "https://api.groq.com/openai/v1/chat/completions"

    async def generate(
        self,
        system_prompt: str,
        conversation_history: list[dict],
        response_format: str = "text",
    ) -> str:
        if not settings.fallback_api_key:
            raise RuntimeError("FALLBACK_API_KEY is not configured")

        payload: dict = {
            "model": settings.fallback_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                *conversation_history,
            ],
        }
        if response_format == "json":
            payload["response_format"] = {"type": "json_object"}

        if settings.fallback_model.startswith("openai/gpt-oss"):
            payload["reasoning_effort"] = "low"

        headers = {
            "Authorization": f"Bearer {settings.fallback_api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                self.API_URL,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()

        return response.json()["choices"][0]["message"]["content"]


class GeminiLLM(BaseLLM):
    API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    async def generate(
        self,
        system_prompt: str,
        conversation_history: list[dict],
        response_format: str = "text",
    ) -> str:
        if not settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY is not configured")

        contents = [
            {
                "role": "model" if turn["role"] == "assistant" else "user",
                "parts": [{"text": turn["content"]}],
            }
            for turn in conversation_history
        ]
        payload: dict = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
        }
        if response_format == "json":
            payload["generationConfig"] = {
                "responseMimeType": "application/json",
            }

        if settings.llm_model.startswith("gemini-3"):
            payload.setdefault("generationConfig", {})["thinkingConfig"] = {"thinkingLevel": "low"}

        url = f"{self.API_BASE_URL}/{settings.llm_model}:generateContent"
        headers = {"x-goog-api-key": settings.llm_api_key}

        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
            response = await _post_gemini_with_retry(client, url, headers, payload)

        candidates = response.json().get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        result = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        if not result.strip():
            raise RuntimeError("Gemini returned no answer text")
        return result


class LLMFallbackFailed(Exception):
    """Both the primary LLM and its fallback failed; keeps both errors so the
    caller can say which provider (and which key) was the problem."""

    def __init__(self, primary_error: Exception, fallback_error: Exception) -> None:
        super().__init__(f"primary: {type(primary_error).__name__}; fallback: {type(fallback_error).__name__}")
        self.primary_error = primary_error
        self.fallback_error = fallback_error


class FallbackLLM(BaseLLM):
    def __init__(self, primary: BaseLLM, fallback: BaseLLM) -> None:
        self.primary = primary
        self.fallback = fallback

    async def generate(
        self,
        system_prompt: str,
        conversation_history: list[dict],
        response_format: str = "text",
    ) -> str:
        try:
            return await self.primary.generate(
                system_prompt,
                conversation_history,
                response_format,
            )
        except Exception as primary_error:
            logger.warning(
                "Primary LLM failed; retrying with fallback provider",
            )
            try:
                return await self.fallback.generate(
                    system_prompt,
                    conversation_history,
                    response_format,
                )
            except Exception as fallback_error:
                raise LLMFallbackFailed(primary_error, fallback_error) from fallback_error


def get_llm() -> BaseLLM:
    primary = GeminiLLM()
    if not settings.fallback_api_key:
        return primary
    fallback = GroqLLM()
    return FallbackLLM(primary, fallback)
