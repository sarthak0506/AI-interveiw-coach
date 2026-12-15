"""Watches the student's camera frames and raises integrity alerts.

Analysis runs in a worker thread and never blocks frames: if the previous
sample is still being analysed (or local Whisper is busy), a sample is skipped.
"""
import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import numpy as np
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InputImageRawFrame,
    TTSSpeakFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame

from app.config import settings
from app.live.integrity import AlertEvent
from app.live.interviewer import NUDGES
from app.live.speech import local_stt_busy
from app.live.state import LiveState, elapsed

logger = logging.getLogger(__name__)


def alert_message(event: AlertEvent) -> dict:
    return {
        "type": "proctor_alert",
        "incident": event.incident,
        "message": event.message,
        "counts": event.counts,
    }


def _to_rgb(frame: InputImageRawFrame) -> np.ndarray | None:
    width, height = frame.size
    channels = {None: 3, "RGB": 3, "RGBA": 4}.get(frame.format)
    if channels is None or len(frame.image) != width * height * channels:
        return None
    pixels = np.frombuffer(frame.image, np.uint8).reshape(height, width, channels)
    return pixels[:, :, :3]


class ProctorProcessor(FrameProcessor):
    def __init__(
        self,
        state: LiveState,
        analyzer,
        clock: Callable[[], float] = time.monotonic,
        on_alert: Callable[[AlertEvent], Awaitable[None]] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._state = state
        self._analyzer = analyzer
        self._clock = clock
        self._on_alert = on_alert
        self._last_sample: float | None = None
        self._analysis: asyncio.Task | None = None
        self._held_nudges: list[str] = []
        self.last_video_frame_at: float | None = None
        self.fps = settings.live_vision_fps
        self.bot_speaking = False

    def use_fallback_rate(self) -> None:
        self.fps = settings.live_vision_fps_fallback

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStartedSpeakingFrame):
            self.bot_speaking = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self.bot_speaking = False
            await self._flush_nudges()
        elif isinstance(frame, InputImageRawFrame) and direction == FrameDirection.DOWNSTREAM:
            # Consumed here: camera frames reaching the context aggregators would split
            # the bot's replies into fragments in the LLM context.
            self.last_video_frame_at = self._clock()
            self._state.last_video_frame_at = self.last_video_frame_at
            self._maybe_sample(frame)
            return
        await self.push_frame(frame, direction)

    async def push_alert(self, event: AlertEvent) -> None:
        await self.push_frame(RTVIServerMessageFrame(data=alert_message(event)))
        if event.speak and event.incident in NUDGES:
            self._held_nudges.append(NUDGES[event.incident])
            if not self.bot_speaking:
                await self._flush_nudges()
        if self._on_alert:
            await self._on_alert(event)

    async def cleanup(self) -> None:
        if self._analysis and not self._analysis.done():
            await self.cancel_task(self._analysis)
        await super().cleanup()

    def _maybe_sample(self, frame: InputImageRawFrame) -> None:
        now = self._clock()
        if self._analysis and not self._analysis.done():
            return
        # Keep proctoring active while local Whisper transcribes. Use a lower
        # sample rate during CPU-heavy transcription instead of dropping frames.
        fps = self.fps
        if local_stt_busy():
            fps = min(fps, max(0.1, settings.live_vision_fps_fallback))
        if self._last_sample is not None and now - self._last_sample < 1 / max(0.1, fps):
            return
        rgb = _to_rgb(frame)
        if rgb is None:
            return
        self._last_sample = now
        self._analysis = self.create_task(self._analyze(rgb, now))

    async def _analyze(self, rgb: np.ndarray, now: float) -> None:
        try:
            observation = await asyncio.to_thread(self._analyzer.analyze, rgb)
        except Exception as error:
            logger.warning("Camera analysis failed (%s)", type(error).__name__)
            return
        t = round(elapsed(self._state, now), 2)
        for event in self._state.tracker.observe(t, observation):
            await self.push_alert(event)

    async def _flush_nudges(self) -> None:
        while self._held_nudges:
            await self.push_frame(TTSSpeakFrame(self._held_nudges.pop(0)))
