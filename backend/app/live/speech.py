"""Speech and LLM services for the live pipeline, with cloud-first failover to local models."""
import logging
from collections.abc import Callable

from pipecat.pipeline.llm_switcher import LLMSwitcher
from pipecat.pipeline.service_switcher import ServiceSwitcher, ServiceSwitcherStrategyFailover
from pipecat.services.google.llm import GoogleLLMService
from pipecat.services.groq.stt import GroqSTTService
from pipecat.services.piper.tts import PiperTTSService
from pipecat.frames.frames import ManuallySwitchServiceFrame
from pipecat.services.sarvam.stt import SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.services.whisper.stt import WhisperSTTService
from pipecat.transcriptions.language import Language

from app.agents.local_speech import piper_path, whisper_model, whisper_path
from app.config import settings

logger = logging.getLogger(__name__)
_stt_jobs = 0
_fallback_listeners: list[Callable[[], None]] = []


def local_stt_busy() -> bool:
    """True while local Whisper is transcribing (the CPU is fully used)."""
    return _stt_jobs > 0


def on_fallback(callback: Callable[[], None]) -> None:
    _fallback_listeners.append(callback)


def remove_fallback_listener(callback: Callable[[], None]) -> None:
    if callback in _fallback_listeners:
        _fallback_listeners.remove(callback)


def _language(code: str, default: Language) -> Language:
    try:
        return Language(code)
    except ValueError:
        return default


class SharedWhisperSTTService(WhisperSTTService):
    """Pipecat Whisper that reuses the model already loaded for local speech."""

    def __init__(self, **kwargs) -> None:
        super().__init__(
            device="cpu",
            compute_type="int8",
            settings=WhisperSTTService.Settings(model=str(whisper_path()), language=Language.EN),
            **kwargs,
        )

    def _load(self) -> None:
        self._model = whisper_model()

    async def run_stt(self, audio: bytes):
        global _stt_jobs
        _stt_jobs += 1
        try:
            async for frame in super().run_stt(audio):
                yield frame
        finally:
            _stt_jobs -= 1


def _failover(services: list) -> ServiceSwitcher:
    switcher = ServiceSwitcher(services=services, strategy_type=ServiceSwitcherStrategyFailover)

    @switcher.strategy.event_handler("on_service_switched")
    async def _switched(strategy, service):
        logger.warning("Live speech switched to %s", service.name)
        for callback in list(_fallback_listeners):
            callback()

    return switcher


def make_stt():
    local = SharedWhisperSTTService()
    services = []
    if settings.live_speech_mode == "sarvam" and settings.sarvam_api_key:
        # Realtime STT streams interim transcripts; manual endpointing leaves
        # turn boundaries to Silero VAD and the turn strategies below.
        services.append(SarvamRealtimeSTTService(
            api_key=settings.sarvam_api_key,
            endpointing="manual",
            settings=SarvamRealtimeSTTService.Settings(
                language=_language(settings.sarvam_target_language, Language.EN_IN)
            ),
        ))
    if settings.groq_api_key:
        # Groq's hosted Whisper is substantially faster than running the small
        # model on this machine's CPU. Keep local Whisper as an automatic backup.
        services.append(GroqSTTService(
            api_key=settings.groq_api_key,
            settings=GroqSTTService.Settings(model="whisper-large-v3-turbo", language=Language.EN),
        ))
    services.append(local)
    return services[0] if len(services) == 1 else _failover(services)


def make_tts():
    local = PiperTTSService(
        download_dir=piper_path().parent,
        settings=PiperTTSService.Settings(voice=settings.local_tts_voice),
    )
    if settings.live_speech_mode != "sarvam" or not settings.sarvam_api_key:
        return local
    sarvam = SarvamTTSService(
        api_key=settings.sarvam_api_key,
        settings=SarvamTTSService.Settings(
            model=settings.sarvam_model,
            voice=settings.sarvam_speaker,
            language=_language(settings.sarvam_target_language, Language.EN_IN),
        ),
    )
    return _failover([sarvam, local])


def make_llm():
    gemini = GoogleLLMService(
        api_key=settings.llm_api_key,
        settings=GoogleLLMService.Settings(model=settings.llm_model),
    )
    if not settings.fallback_api_key:
        return gemini
    from pipecat.services.groq.llm import GroqLLMService

    groq = GroqLLMService(
        api_key=settings.fallback_api_key,
        settings=GroqLLMService.Settings(model=settings.fallback_model),
    )
    return LLMSwitcher(llms=[gemini, groq], strategy_type=ServiceSwitcherStrategyFailover)


def next_service(switcher, failed):
    """The backup to switch to when the active service errors, or None.

    Pipecat's failover strategy only switches for permanent errors (auth, invalid
    request); quota, rate-limit, 5xx, timeouts and dropped sockets leave the
    service "usable", so the live bot switches explicitly.
    """
    if not isinstance(switcher, ServiceSwitcher) or switcher.strategy.active_service is not failed:
        return None
    others = [service for service in switcher.services if service is not failed]
    return others[0] if others else None


def failover_frames(switchers, failed) -> list[ManuallySwitchServiceFrame]:
    frames = []
    for switcher in switchers:
        backup = next_service(switcher, failed)
        if backup is not None:
            frames.append(ManuallySwitchServiceFrame(service=backup))
    return frames
