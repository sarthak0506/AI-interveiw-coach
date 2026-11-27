"""One Pipecat pipeline per WebRTC connection, driving a live interview."""
import asyncio
import logging
import time

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    EndFrame,
    FunctionCallResultProperties,
    LLMMessagesAppendFrame,
    LLMRunFrame,
    TTSSpeakFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.services.llm_service import FunctionCallParams, LLMService
from pipecat.transports.base_transport import TransportParams, VideoInSourceParams
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.workers.runner import WorkerRunner

from app.config import settings
from app.database import SessionLocal
from app.live.interviewer import (
    LLM_APOLOGY,
    LLM_GIVE_UP,
    TOOLS,
    follow_up_limit_note,
    handle_end_interview,
    handle_next_question,
    idle_note,
    llm_failure_action,
    note_bot_turn,
    rejoin_note,
    strip_system_lines,
    time_up_note,
)
from app.live.proctor import ProctorProcessor, alert_message
from app.live.transcript import BotSpeechCollector
from app.live.scoring import score_live_attempt
from app.live.speech import failover_frames, make_llm, make_stt, make_tts, on_fallback, remove_fallback_listener
from app.live.state import (
    LiveState,
    end_state as _end_state,
    expired_states,
    TranscriptEntry,
    elapsed,
    end_state,
    mark_connected,
    mark_disconnected,
    persist,
    time_cap,
)
from app.live.vision import VisionAnalyzer

logger = logging.getLogger(__name__)
NOTE_PREFIX = "[Interview system note, not said by the candidate] "
CONNECT_TIMEOUT_SECONDS = 30.0
active_workers: dict[int, PipelineWorker] = {}
_scoring_started: set[int] = set()


def build_user_params() -> LLMUserAggregatorParams:
    # No custom turn strategies: Pipecat's default stop strategy is Smart Turn v3,
    # which waits through thinking pauses instead of replying at every silence.
    return LLMUserAggregatorParams(
        vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.2)),
        user_idle_timeout=settings.live_idle_seconds,
    )


def connect_timed_out(started_at: float, now: float, connected: bool) -> bool:
    """A pipeline whose browser never connected must not hold the server forever."""
    return not connected and now - started_at > CONNECT_TIMEOUT_SECONDS


async def reap_expired(now: float, save=None, schedule=None) -> list[int]:
    """End interviews whose rejoin window passed and score them; one failure never stops the rest."""
    save = save or _save_state
    schedule = schedule or schedule_scoring
    ended = []
    for state in expired_states(now):
        _end_state(state, "disconnected", now)
        try:
            await asyncio.to_thread(save, state)
            schedule(state.attempt_id)
            ended.append(state.attempt_id)
        except Exception:
            logger.exception("Could not finish expired live interview %s", state.attempt_id)
    return ended


def save(state: LiveState) -> None:
    db = SessionLocal()
    try:
        persist(db, state)
    finally:
        db.close()


_save_state = save


def schedule_scoring(attempt_id: int) -> None:
    if attempt_id in _scoring_started:
        return
    _scoring_started.add(attempt_id)

    async def _run() -> None:
        db = SessionLocal()
        try:
            await score_live_attempt(db, attempt_id)
        finally:
            db.close()

    asyncio.get_running_loop().create_task(_run())


def _note(text: str) -> dict:
    return {"role": "system", "content": NOTE_PREFIX + text}


async def end_live(state: LiveState) -> None:
    """End the running call for this state, if any (used by the End button endpoint)."""
    worker = active_workers.get(state.attempt_id)
    if worker is not None:
        await worker.queue_frames([
            RTVIServerMessageFrame(data={"type": "interview_ended", "reason": state.ended_reason}),
            EndFrame(),
        ])


async def run_live_bot(connection, state: LiveState) -> None:
    analyzer = await asyncio.to_thread(VisionAnalyzer)
    transport = SmallWebRTCTransport(
        webrtc_connection=connection,
        params=TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            video_in_enabled=True,
            video_in_sources={"camera": VideoInSourceParams(framerate=max(1, round(settings.live_vision_fps)))},
        ),
    )
    llm = make_llm()
    context = LLMContext(messages=list(state.messages), tools=TOOLS)
    aggregators = LLMContextAggregatorPair(context, user_params=build_user_params())
    proctor = ProctorProcessor(state, analyzer, on_alert=lambda event: asyncio.to_thread(save, state))
    flags = {"connected": False, "moved_on": False, "ending": False, "limit_noted": -1, "llm_failures": 0}

    async def on_bot_line(text: str) -> None:
        text = strip_system_lines(text)
        if not text:
            return
        flags["llm_failures"] = 0
        previous = state.transcript[-1].speaker if state.transcript else None
        if flags["moved_on"]:
            flags["moved_on"] = False
        elif previous == "candidate":
            note_bot_turn(state)
        state.transcript.append(TranscriptEntry("bot", text, now_t(), state.question_index))
        limit = follow_up_limit_note(state)
        if limit and flags["limit_noted"] != state.question_index:
            context.add_message(_note(limit))
            flags["limit_noted"] = state.question_index
        await asyncio.to_thread(save, state)

    stt, tts = make_stt(), make_tts()
    pipeline = Pipeline([
        transport.input(), proctor, stt, aggregators.user(), llm, tts,
        transport.output(), BotSpeechCollector(on_bot_line), aggregators.assistant(),
    ])
    worker = PipelineWorker(pipeline, params=PipelineParams(), idle_timeout_secs=None)
    active_workers[state.attempt_id] = worker
    on_fallback(proctor.use_fallback_rate)
    rejoining = bool(state.transcript)

    def now_t() -> float:
        return round(elapsed(state, time.monotonic()), 2)

    async def finish_after_speech() -> None:
        await asyncio.sleep(1.0)
        for _ in range(100):
            if not proctor.bot_speaking:
                break
            await asyncio.sleep(0.2)
        await end_live(state)

    async def next_question(params: FunctionCallParams) -> None:
        result = handle_next_question(state)
        flags["moved_on"] = "question" in result
        save(state)
        await params.result_callback(result)

    async def end_interview(params: FunctionCallParams) -> None:
        handle_end_interview(state)
        flags["ending"] = True
        save(state)
        await params.result_callback({"ok": True}, properties=FunctionCallResultProperties(run_llm=False))
        asyncio.get_running_loop().create_task(finish_after_speech())

    llm.register_function("next_question", next_question)
    llm.register_function("end_interview", end_interview)

    async def send_progress() -> None:
        await worker.queue_frame(RTVIServerMessageFrame(data={
            "type": "interview_state",
            "question_number": state.question_index + 1,
            "question_count": len(state.questions),
            "elapsed": round(elapsed(state, time.monotonic())),
            "cap": round(time_cap(state)),
            "counts": state.tracker.counts,
        }))

    async def ticker() -> None:
        time_up_at = None
        started_at = time.monotonic()
        while True:
            await asyncio.sleep(5)
            if connect_timed_out(started_at, time.monotonic(), flags["connected"]):
                logger.warning("Live interview %s: browser never connected; stopping", state.attempt_id)
                await worker.cancel()
                return
            if not flags["connected"]:
                continue
            await send_progress()
            now = time.monotonic()
            if flags["ending"]:
                continue
            if time_up_at is None and elapsed(state, now) >= time_cap(state):
                state.ended_reason = state.ended_reason or "time_up"
                time_up_at = now
                await worker.queue_frame(LLMMessagesAppendFrame(messages=[_note(time_up_note())], run_llm=True))
            elif time_up_at is not None and now - time_up_at >= 30:
                flags["ending"] = True
                await end_live(state)

    async def retry_llm(delay: float) -> None:
        await asyncio.sleep(delay)
        if not flags["ending"]:
            await worker.queue_frame(LLMRunFrame())

    @worker.event_handler("on_pipeline_error")
    async def on_pipeline_error(worker_, frame) -> None:
        # Quota, 5xx, timeouts and dropped sockets don't make Pipecat fail over by
        # itself: switch the failing service (Sarvam speech or the LLM) to its backup.
        failed = getattr(frame, "processor", None)
        switches = failover_frames([stt, tts, llm], failed)
        for switch in switches:
            logger.warning("Live interview switching %s to %s", failed.name, switch.service.name)
        if switches:
            await worker.queue_frames(switches)
        if flags["ending"] or not isinstance(failed, LLMService):
            return
        flags["llm_failures"] += 1
        action, delay = llm_failure_action(flags["llm_failures"])
        logger.warning("Live interview LLM failure %s: %s", flags["llm_failures"], action)
        if action == "give_up":
            flags["ending"] = True
            state.ended_reason = state.ended_reason or "error"
            await worker.queue_frame(TTSSpeakFrame(LLM_GIVE_UP))
            asyncio.get_running_loop().create_task(finish_after_speech())
            return
        if action == "apologize":
            await worker.queue_frame(TTSSpeakFrame(LLM_APOLOGY))
        asyncio.get_running_loop().create_task(retry_llm(delay))

    @transport.event_handler("on_client_connected")
    async def on_connected(transport, client) -> None:
        flags["connected"] = True
        mark_connected(state, time.monotonic())
        save(state)

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(transport, client) -> None:
        await worker.cancel()

    @worker.rtvi.event_handler("on_client_ready")
    async def on_ready(rtvi) -> None:
        if rejoining:
            for event in state.pending_alerts:
                await worker.queue_frame(RTVIServerMessageFrame(data=alert_message(event)))
            state.pending_alerts.clear()
            await worker.queue_frame(LLMMessagesAppendFrame(messages=[_note(rejoin_note(state))], run_llm=True))
        else:
            await worker.queue_frame(LLMRunFrame())
        await send_progress()

    @worker.rtvi.event_handler("on_client_message")
    async def on_message(rtvi, message) -> None:
        data = message.data or {}
        if message.type != "integrity" or data.get("kind") not in ("tab_switch", "camera_off"):
            return
        for event in state.tracker.client_signal(now_t(), data["kind"], bool(data.get("active"))):
            await proctor.push_alert(event)

    @aggregators.user().event_handler("on_user_turn_stopped")
    async def on_user_turn(aggregator, strategy, message) -> None:
        text = (message.content or "").strip() if isinstance(message.content, str) else ""
        if text:
            state.transcript.append(TranscriptEntry("candidate", text, now_t(), state.question_index))
            save(state)

    @aggregators.user().event_handler("on_user_turn_idle")
    async def on_idle(aggregator) -> None:
        if flags["ending"]:
            return
        note = idle_note(state)
        if note:
            await worker.queue_frame(LLMMessagesAppendFrame(messages=[_note(note)], run_llm=True))

    ticker_task = asyncio.get_running_loop().create_task(ticker())
    try:
        await WorkerRunner(handle_sigint=False).run(worker)
    except Exception:
        logger.exception("Live interview pipeline for attempt %s failed", state.attempt_id)
    finally:
        ticker_task.cancel()
        remove_fallback_listener(proctor.use_fallback_rate)
        active_workers.pop(state.attempt_id, None)
        now = time.monotonic()
        state.messages = context.get_messages()
        if state.ended_reason:
            end_state(state, state.ended_reason, now)
        elif flags["connected"]:
            mark_disconnected(state, now)
        else:
            # Never connected (e.g. ICE failed): allow a retry without counting a drop.
            state.status = "waiting_rejoin"
            state.rejoin_deadline = now + settings.live_rejoin_seconds
        save(state)
        if state.status == "ended":
            schedule_scoring(state.attempt_id)
        await asyncio.to_thread(analyzer.close)
        try:
            await connection.disconnect()
        except Exception:
            pass
