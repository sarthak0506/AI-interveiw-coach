import base64
import logging
from abc import ABC, abstractmethod

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class BaseTTS(ABC):
    @abstractmethod
    async def synthesize(self, text: str) -> bytes:
        raise NotImplementedError


class SarvamTTS(BaseTTS):
    API_URL = "https://api.sarvam.ai/text-to-speech"

    async def synthesize(self, text: str) -> bytes:
        if not settings.sarvam_api_key:
            raise RuntimeError("SARVAM_API_KEY is not configured")

        headers = {
            "API-Subscription-Key": settings.sarvam_api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text": text,
            "language_code": settings.sarvam_target_language,
            "speaker": settings.sarvam_speaker,
            "model": settings.sarvam_model,
            "output_audio_codec": "wav",
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                self.API_URL,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()

        return base64.b64decode(response.json()["audios"][0])


class SupertonicTTS(BaseTTS):
    async def synthesize(self, text: str) -> bytes:
        url = f"{settings.supertonic_endpoint}/v1/tts"
        payload = {
            "text": text,
            "voice": settings.supertonic_voice,
            "lang": "en",
            "response_format": "wav",
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()

        return response.content


class ElevenLabsTTS(BaseTTS):
    API_BASE_URL = "https://api.elevenlabs.io/v1/text-to-speech"

    async def synthesize(self, text: str) -> bytes:
        if not settings.elevenlabs_api_key:
            raise RuntimeError("ELEVENLABS_API_KEY is not configured")
        if not settings.elevenlabs_voice_id:
            raise RuntimeError("ELEVENLABS_VOICE_ID is not configured")

        url = f"{self.API_BASE_URL}/{settings.elevenlabs_voice_id}"
        headers = {"xi-api-key": settings.elevenlabs_api_key}
        payload = {
            "text": text,
            "model_id": settings.elevenlabs_model,
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                url,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()

        return response.content


class FallbackTTS(BaseTTS):
    def __init__(self, primary: BaseTTS, fallback: BaseTTS) -> None:
        self.primary = primary
        self.fallback = fallback

    async def synthesize(self, text: str) -> bytes:
        try:
            return await self.primary.synthesize(text)
        except Exception:
            logger.warning(
                "Speech provider failed; using local Piper",
            )
            return await self.fallback.synthesize(text)


def get_tts(primary_provider: str) -> BaseTTS:
    from app.agents.local_speech import LocalTTS
    if primary_provider not in {"sarvam", "supertonic", "local", "elevenlabs"}:
        raise ValueError(f"Unsupported TTS provider: {primary_provider}")
    local = LocalTTS()
    if primary_provider == "sarvam" and settings.sarvam_api_key:
        return FallbackTTS(SarvamTTS(), local)
    if primary_provider == "supertonic":
        return FallbackTTS(SupertonicTTS(), local)
    if primary_provider == "elevenlabs" and settings.elevenlabs_api_key and settings.elevenlabs_voice_id:
        return FallbackTTS(ElevenLabsTTS(), local)
    return local
