"""CPU-only speech; models live in backend/models, never in the Git repository."""
import asyncio
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock
import wave

from app.config import settings

BACKEND_DIR = Path(__file__).resolve().parents[2]
STT_LOCK = Lock()
TTS_LOCK = Lock()


def model_root() -> Path:
    path = Path(settings.local_models_dir)
    return path if path.is_absolute() else BACKEND_DIR / path


def whisper_path() -> Path:
    return model_root() / f"faster-whisper-{settings.local_stt_model}"


def piper_path() -> Path:
    return model_root() / "piper" / f"{settings.local_tts_voice}.onnx"


@lru_cache(maxsize=1)
def whisper_model():
    from faster_whisper import WhisperModel
    return WhisperModel(str(whisper_path()), device="cpu", compute_type="int8",
                        cpu_threads=settings.local_speech_threads, local_files_only=True)


@lru_cache(maxsize=1)
def piper_voice():
    from piper import PiperVoice
    return PiperVoice.load(str(piper_path()))


def transcribe_sync(audio: bytes) -> str:
    with STT_LOCK:
        segments, _ = whisper_model().transcribe(
            BytesIO(audio), beam_size=5, vad_filter=True,
            language=settings.local_stt_language or None,
            condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()


def synthesize_sync(text: str) -> bytes:
    with TTS_LOCK:
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            piper_voice().synthesize_wav(text, wav_file)
        return buffer.getvalue()


class LocalSTT:
    async def transcribe(self, audio_bytes: bytes, filename="audio.wav", content_type="audio/wav") -> str:
        return await asyncio.to_thread(transcribe_sync, audio_bytes)


class LocalTTS:
    async def synthesize(self, text: str) -> bytes:
        return await asyncio.to_thread(synthesize_sync, text)
