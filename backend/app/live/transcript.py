"""Collects what the interviewer actually said, one line per speaking turn.

Pipecat's assistant-turn event fires before the spoken words arrive, so it is
empty for streaming TTS; the words themselves (TTSTextFrames) reach the output
side as the audio plays. This sits after the output transport and flushes a
line each time the bot stops speaking.
"""
import asyncio
from collections.abc import Awaitable, Callable

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    CancelFrame,
    EndFrame,
    Frame,
    TTSTextFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


class BotSpeechCollector(FrameProcessor):
    """BotStoppedSpeakingFrame is a system frame and can overtake the last queued
    words, so the line is flushed shortly after the bot stops (or as soon as it
    starts speaking again)."""

    def __init__(self, on_line: Callable[[str], Awaitable[None]], flush_delay: float = 0.5, **kwargs) -> None:
        super().__init__(**kwargs)
        self._on_line = on_line
        self._flush_delay = flush_delay
        self._parts: list[str] = []
        self._pending: asyncio.Task | None = None

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TTSTextFrame) and direction == FrameDirection.DOWNSTREAM:
            self._parts.append(frame.text if frame.includes_inter_frame_spaces else f" {frame.text} ")
        elif isinstance(frame, BotStartedSpeakingFrame):
            await self._flush_now()
        elif isinstance(frame, BotStoppedSpeakingFrame):
            if self._pending is None or self._pending.done():
                self._pending = self.create_task(self._flush_later())
        elif isinstance(frame, (EndFrame, CancelFrame)):
            await self._flush_now()
        await self.push_frame(frame, direction)

    async def _flush_later(self) -> None:
        await asyncio.sleep(self._flush_delay)
        await self._flush()

    async def _flush_now(self) -> None:
        if self._pending is not None and not self._pending.done():
            await self.cancel_task(self._pending)
        self._pending = None
        await self._flush()

    async def _flush(self) -> None:
        text = " ".join("".join(self._parts).split())
        self._parts = []
        if text:
            await self._on_line(text)
