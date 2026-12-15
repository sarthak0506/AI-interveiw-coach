import itertools
import unittest
from unittest.mock import patch

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InputImageRawFrame, TTSSpeakFrame, TTSTextFrame
from pipecat.pipeline.llm_switcher import LLMSwitcher
from pipecat.pipeline.service_switcher import ServiceSwitcher, ServiceSwitcherStrategyFailover
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.services.google.llm import GoogleLLMService
from pipecat.services.groq.stt import GroqSTTService
from pipecat.services.sarvam.stt import SarvamRealtimeSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.tests.utils import SleepFrame, run_test

from app.config import settings
from app.live import speech
from app.live.bot import build_user_params, connect_timed_out, reap_expired
from app.live.integrity import FrameObservation
from app.live.proctor import ProctorProcessor
from app.live.transcript import BotSpeechCollector
from app.live.state import LiveState, mark_connected


class FakeAnalyzer:
    def __init__(self, observation):
        self.observation = observation
        self.calls = 0

    def analyze(self, rgb):
        self.calls += 1
        return self.observation


def image_frame():
    return InputImageRawFrame(image=bytes(4 * 4 * 3), size=(4, 4), format="RGB")


def clock_from(start=0.5, step=0.5):
    values = itertools.count()
    return lambda: start + next(values) * step


class SpeechServiceTests(unittest.TestCase):
    def test_speech_services_fail_over(self):
        with patch.object(settings, "live_speech_mode", "sarvam"), patch.object(settings, "sarvam_api_key", "test-only"), patch.object(settings, "groq_api_key", ""):
            stt, tts = speech.make_stt(), speech.make_tts()
        for switcher, primary in ((stt, SarvamRealtimeSTTService), (tts, SarvamTTSService)):
            self.assertIsInstance(switcher, ServiceSwitcher)
            self.assertIsInstance(switcher.strategy, ServiceSwitcherStrategyFailover)
            self.assertEqual(len(switcher.services), 2)
            self.assertIsInstance(switcher.services[0], primary)

        with patch.object(settings, "sarvam_api_key", ""), patch.object(settings, "groq_api_key", ""):
            self.assertIsInstance(speech.make_stt(), speech.SharedWhisperSTTService)
            self.assertNotIsInstance(speech.make_tts(), ServiceSwitcher)

    def test_live_stt_uses_configured_groq_with_local_fallback(self):
        with patch.object(settings, "live_speech_mode", "local"), patch.object(settings, "groq_api_key", "test-only"):
            stt = speech.make_stt()
        self.assertIsInstance(stt, ServiceSwitcher)
        self.assertIsInstance(stt.services[0], GroqSTTService)
        self.assertIsInstance(stt.services[1], speech.SharedWhisperSTTService)

    def test_llm_fails_over_to_groq_when_configured(self):
        with patch.object(settings, "llm_api_key", "test-only"), patch.object(settings, "fallback_api_key", "test-only"):
            llm = speech.make_llm()
        self.assertIsInstance(llm, LLMSwitcher)
        self.assertIsInstance(llm.services[0], GoogleLLMService)

        with patch.object(settings, "llm_api_key", "test-only"), patch.object(settings, "fallback_api_key", ""):
            self.assertIsInstance(speech.make_llm(), GoogleLLMService)

    def test_failover_frames_switch_failing_sarvam_to_local(self):
        with patch.object(settings, "live_speech_mode", "sarvam"), patch.object(settings, "sarvam_api_key", "test-only"), patch.object(settings, "groq_api_key", ""):
            stt, tts = speech.make_stt(), speech.make_tts()
        sarvam_stt, whisper = stt.services
        sarvam_tts, piper = tts.services

        frames = speech.failover_frames([stt, tts], sarvam_stt)
        self.assertEqual([f.service for f in frames], [whisper])
        self.assertEqual([f.service for f in speech.failover_frames([stt, tts], sarvam_tts)], [piper])
        self.assertEqual(speech.failover_frames([stt, tts], object()), [])

    def test_realtime_stt_uses_pipeline_turns(self):
        with patch.object(settings, "live_speech_mode", "sarvam"), patch.object(settings, "sarvam_api_key", "test-only"):
            sarvam = speech.make_stt().services[0]
        self.assertIsInstance(sarvam, SarvamRealtimeSTTService)
        self.assertEqual(sarvam._endpointing, "manual")

    def test_next_llm_switches_away_from_failing_active_model(self):
        with patch.object(settings, "llm_api_key", "test-only"), patch.object(settings, "fallback_api_key", "test-only"):
            llm = speech.make_llm()
        gemini, groq = llm.services
        self.assertIs(speech.next_service(llm, gemini), groq)
        self.assertIsNone(speech.next_service(llm, groq))  # groq is not the active model

        with patch.object(settings, "llm_api_key", "test-only"), patch.object(settings, "fallback_api_key", ""):
            single = speech.make_llm()
        self.assertIsNone(speech.next_service(single, single))


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def test_connect_watchdog(self):
        self.assertFalse(connect_timed_out(started_at=0, now=59, connected=False))
        self.assertTrue(connect_timed_out(started_at=0, now=61, connected=False))
        self.assertFalse(connect_timed_out(started_at=0, now=500, connected=True))

    async def test_reaper_survives_a_failing_save(self):
        from app.live import state as live_state
        from app.live.state import mark_disconnected
        live_state.registry.clear()
        self.addCleanup(live_state.registry.clear)
        first = LiveState(attempt_id=1, session_id=1, user_id=1, questions=["Q"])
        second = LiveState(attempt_id=2, session_id=2, user_id=1, questions=["Q"])
        for item in (first, second):
            live_state.registry[item.attempt_id] = item
            mark_connected(item, 0)
            mark_disconnected(item, 1)
        scored = []

        def save(item):
            if item.attempt_id == 1:
                raise RuntimeError("db locked")

        with self.assertLogs("app.live.bot", level="ERROR"):
            ended = await reap_expired(500, save=save, schedule=scored.append)

        self.assertEqual(ended, [2])
        self.assertEqual(scored, [2])
        self.assertEqual((first.status, second.status), ("ended", "ended"))


class TurnDetectionTests(unittest.TestCase):
    def test_turn_detection_uses_smart_turn(self):
        params = build_user_params()
        self.assertIsInstance(params.vad_analyzer, SileroVADAnalyzer)
        self.assertEqual(params.vad_analyzer.params.stop_secs, 0.4)
        self.assertEqual(len(params.user_turn_strategies.stop), 2)
        self.assertEqual(params.user_idle_timeout, 10)


class ProctorProcessorTests(unittest.IsolatedAsyncioTestCase):
    def make_state(self):
        state = LiveState(attempt_id=1, session_id=1, user_id=1, questions=["Q1"])
        mark_connected(state, 0)
        return state

    async def run_frames(self, observation, count=6):
        analyzer = FakeAnalyzer(observation)
        proctor = ProctorProcessor(self.make_state(), analyzer, clock=clock_from())
        frames = []
        for _ in range(count):
            frames += [image_frame(), SleepFrame(sleep=0.05)]
        down, _ = await run_test(proctor, frames_to_send=frames)
        return down, analyzer

    async def test_proctor_emits_alert_message(self):
        down, _ = await self.run_frames(FrameObservation(1, 1, 0.9, False))
        alerts = [f for f in down if isinstance(f, RTVIServerMessageFrame)]
        self.assertTrue(alerts)
        self.assertEqual(alerts[0].data["type"], "proctor_alert")
        self.assertEqual(alerts[0].data["incident"], "phone_detected")
        self.assertEqual(alerts[0].data["message"], "Phone detected — please put it away.")
        self.assertEqual(alerts[0].data["counts"], {"phone_detected": 1})
        self.assertEqual(sum(isinstance(f, TTSSpeakFrame) for f in down), 1)

    async def test_proctor_consumes_camera_frames(self):
        # Camera frames stop at the proctor so they never reach (and fragment) the LLM context.
        down, analyzer = await self.run_frames(FrameObservation(1, 1, 0.0, False))
        self.assertEqual(sum(isinstance(f, InputImageRawFrame) for f in down), 0)
        self.assertGreater(analyzer.calls, 0)
        self.assertFalse(any(isinstance(f, RTVIServerMessageFrame) for f in down))

    async def test_proctor_keeps_sampling_during_local_transcription(self):
        analyzer = FakeAnalyzer(FrameObservation(1, 1, 0.0, False))
        proctor = ProctorProcessor(self.make_state(), analyzer, clock=clock_from())
        frames = []
        for _ in range(6):
            frames += [image_frame(), SleepFrame(sleep=0.05)]
        with patch("app.live.proctor.local_stt_busy", return_value=True):
            await run_test(proctor, frames_to_send=frames)
        self.assertGreater(analyzer.calls, 0)


class BotSpeechCollectorTests(unittest.IsolatedAsyncioTestCase):
    async def test_collects_spoken_words_into_one_line_per_turn(self):
        lines = []

        async def on_line(text):
            lines.append(text)

        frames = [
            BotStartedSpeakingFrame(),
            TTSTextFrame(text="Hello", text_type="word"), TTSTextFrame(text="there.", text_type="word"),
            BotStoppedSpeakingFrame(),  # may overtake the queued words; the flush waits
            SleepFrame(sleep=0.2),
            BotStartedSpeakingFrame(),
            TTSTextFrame(text="Next", text_type="word"), TTSTextFrame(text="question?", text_type="word"),
            SleepFrame(sleep=0.05),
            BotStoppedSpeakingFrame(),
            SleepFrame(sleep=0.2),
        ]
        down, _ = await run_test(BotSpeechCollector(on_line, flush_delay=0.1), frames_to_send=frames)

        self.assertEqual(lines, ["Hello there.", "Next question?"])
        self.assertEqual(sum(isinstance(f, TTSTextFrame) for f in down), 4)


if __name__ == "__main__":
    unittest.main()
