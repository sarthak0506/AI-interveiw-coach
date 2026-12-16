"""WebRTC signalling and control for the live interview room."""
import asyncio
import logging
import time
from typing import Any
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pipecat.transports.smallwebrtc.connection import IceServer
from pipecat.transports.smallwebrtc.request_handler import (
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import get_current_user, get_db
from app.live.bot import active_bot_tasks, end_live, release_live_connection, run_live_bot, schedule_scoring
from app.live.interviewer import build_live_questions, build_system_prompt
from app.live.proctor import alert_message
from app.live.state import (
    LiveState,
    active_state_for_session,
    can_rejoin,
    end_state,
    elapsed,
    persist,
    registry,
)
from app.models import PracticeAttempt, User
from app.routers.interview import _find_owned_session

router = APIRouter(prefix="/live", tags=["live"])
logger = logging.getLogger(__name__)
request_handler = SmallWebRTCRequestHandler(
    ice_servers=[IceServer(urls=settings.live_stun_server)] if settings.live_stun_server else None
)
_known_connections: dict[str, int] = {}


class OfferRequest(BaseModel):
    sdp: str
    type: str
    pc_id: str | None = None
    restart_pc: bool | None = None
    requestData: Any | None = None


class CandidateIn(BaseModel):
    candidate: str
    sdp_mid: str
    sdp_mline_index: int


class PatchRequest(BaseModel):
    pc_id: str
    candidates: list[CandidateIn]


class IntegritySignal(BaseModel):
    kind: Literal["tab_switch", "camera_off"]
    active: bool


def _new_attempt(db: Session, session, user: User, client_id: str | None = None) -> LiveState:
    attempts = db.query(PracticeAttempt).filter(PracticeAttempt.session_id == session.id).all()
    for attempt in attempts:
        if attempt.status == "in_progress" and attempt.live is None:
            attempt.status = "abandoned"
    attempt = PracticeAttempt(
        session_id=session.id,
        attempt_number=max((item.attempt_number for item in attempts), default=0) + 1,
        status="in_progress",
    )
    db.add(attempt)
    db.commit()
    planned = list(session.questions)
    questions = build_live_questions(
        [question.text for question in planned],
        starts_with_intro=bool(planned) and planned[0].type == "intro",
    )
    state = LiveState(
        attempt_id=attempt.id,
        session_id=session.id,
        user_id=user.id,
        questions=questions,
        client_id=client_id,
        messages=[{
            "role": "system",
            "content": build_system_prompt(
                session.jd_text, session.candidate.resume_text or "", questions, round_type=session.round_type
            ),
        }],
    )
    registry[attempt.id] = state
    persist(db, state)
    return state


async def _resolve_state(db: Session, session, user: User, client_id: str | None = None) -> LiveState:
    now = time.monotonic()
    state = active_state_for_session(session.id)
    # A timed-out/reloaded tab can leave its server reservation in "live" even
    # though the user has no call open. Let that same tab reclaim its attempt.
    if state is not None and state.status == "live" and client_id and state.client_id == client_id:
        await release_live_connection(state)
        state = active_state_for_session(session.id)
        now = time.monotonic()
    if state is not None and state.status == "live" and state.recovery_pending_until is not None:
        # The browser can offer a rejoin as soon as it sees the peer drop, while
        # the prior worker is still in its short ICE recovery window.
        await asyncio.sleep(max(0.0, state.recovery_pending_until - now) + 0.25)
        now = time.monotonic()
        state = active_state_for_session(session.id)
        if state is not None and state.status == "live" and state.connected_since is None:
            settle_by = time.monotonic() + 5
            while state.status == "live" and state.connected_since is None and time.monotonic() < settle_by:
                await asyncio.sleep(0.1)
            now = time.monotonic()
            state = active_state_for_session(session.id)
            if state is not None and state.status == "live" and state.connected_since is None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "The previous connection is still closing. Wait a few seconds, then rejoin.",
                )
        if state is not None and state.status == "live" and state.connected_since is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "This interview is already open in another tab.")
    if state is not None and state.status == "waiting_rejoin" and not can_rejoin(state, now):
        end_state(state, "disconnected", now)
        persist(db, state)
        schedule_scoring(state.attempt_id)
        state = None
    if state is not None:
        if state.status == "live":
            raise HTTPException(status.HTTP_409_CONFLICT, "This interview is already open in another tab.")
        state.status = "live"  # rejoining; reserve it until the bot reports the connection
        state.client_id = client_id or state.client_id
        return state
    return _new_attempt(db, session, user, client_id)


@router.post("/sessions/{session_id}/offer")
async def offer(
    session_id: int,
    body: OfferRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    logger.info("Live interview offer received for session %s", session_id)
    session = _find_owned_session(session_id, db, user)
    request = SmallWebRTCRequest(sdp=body.sdp, type=body.type, pc_id=body.pc_id, restart_pc=body.restart_pc)

    if body.pc_id and body.pc_id in _known_connections:
        return await request_handler.handle_web_request(request, _ignore_connection)

    if not session.questions:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This interview has no questions yet")
    client_id = http_request.headers.get("x-interview-client")
    state = await _resolve_state(db, session, user, client_id)
    request.pc_id = None

    async def start_bot(connection) -> None:
        _known_connections[connection.pc_id] = state.attempt_id
        logger.info("Live interview %s: WebRTC offer accepted", state.attempt_id)

        @connection.event_handler("closed")
        async def _forget(closed_connection) -> None:
            _known_connections.pop(closed_connection.pc_id, None)

        async def run_and_clear() -> None:
            task = asyncio.current_task()
            if task is not None:
                active_bot_tasks[state.attempt_id] = task
            try:
                await run_live_bot(connection, state)
            finally:
                if task is not None and active_bot_tasks.get(state.attempt_id) is task:
                    active_bot_tasks.pop(state.attempt_id, None)

        asyncio.get_running_loop().create_task(run_and_clear())

    try:
        return await request_handler.handle_web_request(request, start_bot)
    except Exception:
        # Signalling failed before any bot ran: release the reservation so a retry can reuse it.
        if state.connected_since is None and state.status == "live":
            state.status = "waiting_rejoin"
            state.rejoin_deadline = time.monotonic() + settings.live_rejoin_seconds
        raise


async def _ignore_connection(connection) -> None:
    return None


@router.patch("/sessions/{session_id}/offer")
async def add_ice_candidates(
    session_id: int,
    body: PatchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _find_owned_session(session_id, db, user)
    await request_handler.handle_patch_request(SmallWebRTCPatchRequest(
        pc_id=body.pc_id,
        candidates=[
            IceCandidate(candidate=item.candidate, sdp_mid=item.sdp_mid, sdp_mline_index=item.sdp_mline_index)
            for item in body.candidates
        ],
    ))
    return {"status": "ok"}


@router.post("/sessions/{session_id}/integrity")
async def report_integrity(
    session_id: int,
    body: IntegritySignal,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Persist browser integrity signals over HTTP so a data-channel hiccup can't drop them."""
    session = _find_owned_session(session_id, db, user)
    state = active_state_for_session(session.id)
    if state is None or state.status != "live":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No live interview is running")

    events = state.tracker.client_signal(round(elapsed(state, time.monotonic()), 2), body.kind, body.active)
    persist(db, state)
    return {
        "counts": state.tracker.counts,
        "alert": alert_message(events[0]) if events else None,
    }


@router.get("/sessions/{session_id}/media-status")
async def media_status(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Expose server-received camera frame health even when WebRTC data messages fail."""
    session = _find_owned_session(session_id, db, user)
    state = active_state_for_session(session.id)
    now = time.monotonic()
    received = bool(
        state and state.status == "live" and state.last_video_frame_at is not None
        and now - state.last_video_frame_at <= 6
    )
    return {"received": received, "status": state.status if state else "offline"}


@router.post("/sessions/{session_id}/end", status_code=status.HTTP_204_NO_CONTENT)
async def end_interview(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    state = active_state_for_session(session.id)
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No live interview is running")
    if state.ended_reason is None:
        state.ended_reason = "ended_by_student"
    if state.status == "waiting_rejoin":
        end_state(state, state.ended_reason, time.monotonic())
        persist(db, state)
        schedule_scoring(state.attempt_id)
    else:
        await end_live(state)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
