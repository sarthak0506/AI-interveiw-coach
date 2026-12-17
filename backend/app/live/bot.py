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
from pipecat.services.tts_service import TTSService
from pipecat.transports.base_transport import TransportParams, VideoInSourceParams
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies, default_user_turn_stop_strategies
from pipecat.workers.runner import WorkerRunner

from app.config import settings
from app.database import SessionLocal
from app.live.interviewer import (
    LLM_APOLOGY,
    CLOSING_LINE,
    LLM_GIVE_UP,
    TOOLS,
    follow_up_limit_note,
    handle_end_interview,
    handle_next_question,
    idle_note,
    is_closing_line,
    llm_failure_action,
    note_bot_turn,
    opening_utterance,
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
# How long a pipeline waits for a browser that never connects before giving up.
# The same tab can always retry sooner (the router releases its stale attempt);
# this only bounds how long a vanished browser holds the interview slot.
CONNECT_TIMEOUT_SECONDS = 60.0
active_workers: dict[int, PipelineWorker] = {}
active_bot_tasks: dict[int, asyncio.Task] = {}
# Attempts whose scoring task is running now. An id leaves the set when its task
# ends, because SQLite can give a later attempt the same id after rows are deleted.
_scoring_started: set[int] = set()


def build_user_params() -> LLMUserAggregatorParams:
    # Keep Smart Turn's contextual end-of-answer decision, and require a short
    # quiet window as well so natural pauses don't split long answers into turns.
    return LLMUserAggregatorParams(
        vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.4)),
        user_turn_strategies=UserTurnStrategies(stop=[
            *default_user_turn_stop_strategies(),
            SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=settings.live_answer_pause_seconds),
        ]),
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
            _scoring_started.discard(attempt_id)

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


async def release_live_connection(state: LiveState) -> None:
    """Stop a stale connection owned by this browser tab before it rejoins."""
    task = active_bot_tasks.get(state.attempt_id)
    if task is not None and task is not asyncio.current_task() and not task.done():
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    worker = active_workers.get(state.attempt_id)
    if worker is not None:
        try:
            await worker.cancel()
        except Exception:
            logger.debug("Live worker %s was already stopping", state.attempt_id)
        deadline = time.monotonic() + 2
        while active_workers.get(state.attempt_id) is worker and time.monotonic() < deadline:
            await asyncio.sleep(0.05)

    # The worker normally persists this transition in its finally block. Cover
    # the case where a timed-out browser left a live reservation without a worker.
    if state.status == "live":
        now = time.monotonic()
        state.active_seconds = elapsed(state, now)
        state.connected_since = None
        state.status = "waiting_rejoin"
        state.rejoin_deadline = now + settings.live_rejoin_seconds
        await asyncio.to_thread(_save_state, state)


async def run_live_bot(connection, state: LiveState) -> None:
    setup_started = time.monotonic()
    analyzer = await asyncio.to_thread(VisionAnalyzer)
    logger.info("Live interview %s: vision models ready in %.2fs", state.attempt_id, time.monotonic() - setup_started)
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
    flags = {
        "connected": False, "connection_lost": False, "camera_enabled": True,
        "client_ready": False, "started": False,
        "opening_sent": False, "moved_on": False, "ending": False,
        "opening_delivered": False, "opening_retry_queued": False,
        "limit_noted": -1, "llm_failures": 0,
    }
    disconnect_task: asyncio.Task | None = None
    media_warning: str | None = None

    async def on_bot_line(text: str) -> None:
        text = strip_system_lines(text)
        if not text:
            return
        if is_closing_line(text):
            closing_heard.set()
        if flags["opening_sent"]:
            flags["opening_delivered"] = True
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

    async def speak_opening() -> None:
        if not flags["connected"] or rejoining or flags["opening_sent"]:
            return
        flags["opening_sent"] = True
        await worker.queue_frame(TTSSpeakFrame(opening_utterance()))

    closing_heard = asyncio.Event()

    async def close_interview() -> None:
        """Say the fixed thank-you line once, then end the call after it has been heard."""
        if flags.get("closing_sent"):
            return
        flags["closing_sent"] = True
        flags["ending"] = True
        await worker.queue_frame(TTSSpeakFrame(CLOSING_LINE))
        try:
            await asyncio.wait_for(closing_heard.wait(), timeout=25)
        except asyncio.TimeoutError:
            logger.warning("Live interview %s: closing line not confirmed; ending anyway", state.attempt_id)
        await end_live(state)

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
        asyncio.get_running_loop().create_task(close_interview())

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

    async def start_when_ready() -> None:
        """Wait for both RTVI readiness and an established media connection before speaking."""
        if flags["started"] or not flags["client_ready"] or not flags["connected"]:
            return
        flags["started"] = True
        if rejoining:
            for event in state.pending_alerts:
                await worker.queue_frame(RTVIServerMessageFrame(data=alert_message(event)))
            state.pending_alerts.clear()
            await worker.queue_frame(LLMMessagesAppendFrame(messages=[_note(rejoin_note(state))], run_llm=True))
        else:
            await speak_opening()
        await send_progress()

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
                # The model never called end_interview: close politely ourselves.
                asyncio.get_running_loop().create_task(close_interview())

    async def watch_media() -> None:
        """Tell the candidate when the server has stopped receiving camera frames."""
        nonlocal media_warning
        while True:
            await asyncio.sleep(2)
            if not flags["connected"] or flags["ending"]:
                continue
            last_frame = proctor.last_video_frame_at
            camera_stale = flags["camera_enabled"] and (
                last_frame is None or time.monotonic() - last_frame > 6
            )
            warning = (
                "Camera feed is not reaching the interview server; integrity monitoring is paused."
                if camera_stale else None
            )
            if warning != media_warning:
                media_warning = warning
                await worker.queue_frame(RTVIServerMessageFrame(data={
                    "type": "media_status", "warning": warning,
                }))

    async def settle_disconnection() -> None:
        """Let the browser's ICE recovery run briefly, then stop generating unheard turns."""
        await asyncio.sleep(12)
        if connection.is_connected():
            return
        flags["connection_lost"] = True
        flags["connected"] = False
        state.recovery_pending_until = None
        now = time.monotonic()
        state.active_seconds = elapsed(state, now)
        state.connected_since = None
        logger.warning("Live interview %s: WebRTC did not recover; pausing for rejoin", state.attempt_id)
        await worker.cancel()
        try:
            await connection.disconnect()
        except Exception:
            logger.debug("WebRTC connection %s already closed", state.attempt_id)

    def cancel_disconnect_timer() -> None:
        nonlocal disconnect_task
        if disconnect_task and not disconnect_task.done():
            disconnect_task.cancel()
        disconnect_task = None

    @connection.event_handler("disconnected")
    async def on_connection_disconnected(connection_) -> None:
        nonlocal disconnect_task
        logger.warning("Live interview %s: WebRTC connection lost; waiting for ICE recovery", state.attempt_id)
        state.recovery_pending_until = time.monotonic() + 12
        if disconnect_task is None or disconnect_task.done():
            disconnect_task = asyncio.get_running_loop().create_task(settle_disconnection())

    @connection.event_handler("connected")
    async def on_connection_recovered(connection_) -> None:
        nonlocal media_warning
        cancel_disconnect_timer()
        if flags["connection_lost"]:
            return
        state.recovery_pending_until = None
        flags["connected"] = True
        mark_connected(state, time.monotonic())
        if media_warning:
            media_warning = None
            await worker.queue_frame(RTVIServerMessageFrame(data={"type": "media_status", "warning": None}))
        logger.info("Live interview %s: WebRTC connection recovered", state.attempt_id)
        await start_when_ready()

    media_task = asyncio.get_running_loop().create_task(watch_media())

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
        if (
            isinstance(failed, TTSService)
            and flags["opening_sent"]
            and not flags["opening_delivered"]
            and not flags["opening_retry_queued"]
        ):
            # The opening is a queued TTS frame, not an LLM turn. If the primary
            # voice fails before producing audio, replay it through the active
            # fallback so the candidate still hears the first question.
            flags["opening_retry_queued"] = True
            logger.warning("Live interview retrying its opening through the active TTS provider")
            await worker.queue_frame(TTSSpeakFrame(opening_utterance()))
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
        nonlocal media_warning
        cancel_disconnect_timer()
        state.recovery_pending_until = None
        flags["connected"] = True
        mark_connected(state, time.monotonic())
        save(state)
        logger.info("Live interview %s: WebRTC media connected", state.attempt_id)
        await start_when_ready()

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(transport, client) -> None:
        # Peer state changes are handled with a short ICE recovery grace period.
        if not connection.is_connected():
            await on_connection_disconnected(connection)

    @worker.rtvi.event_handler("on_client_ready")
    async def on_ready(rtvi) -> None:
        logger.info("Live interview %s: client ready after %.2fs", state.attempt_id, time.monotonic() - setup_started)
        flags["client_ready"] = True
        await start_when_ready()

    @connection.event_handler("track-status")
    async def on_track_status(connection_, receiver_index: int, enabled: bool) -> None:
        # SmallWebRTC uses receiver index 1 for the camera video transceiver.
        if receiver_index == 1:
            flags["camera_enabled"] = enabled
            for event in state.tracker.client_signal(now_t(), "camera_off", not enabled):
                await proctor.push_alert(event)

    @connection.event_handler("track-ended")
    async def on_track_ended(connection_, track) -> None:
        if getattr(track, "kind", None) == "video":
            for event in state.tracker.client_signal(now_t(), "camera_off", True):
                await proctor.push_alert(event)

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
        media_task.cancel()
        cancel_disconnect_timer()
        remove_fallback_listener(proctor.use_fallback_rate)
        active_workers.pop(state.attempt_id, None)
        now = time.monotonic()
        state.messages = context.get_messages()
        if state.ended_reason:
            end_state(state, state.ended_reason, now)
        elif flags["connection_lost"]:
            state.status = "waiting_rejoin"
            state.rejoin_deadline = now + settings.live_rejoin_seconds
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
