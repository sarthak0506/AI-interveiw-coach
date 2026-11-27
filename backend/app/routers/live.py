"""WebRTC signalling and control for the live interview room."""
import asyncio
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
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
from app.live.bot import end_live, run_live_bot, schedule_scoring
from app.live.interviewer import build_system_prompt
from app.live.state import (
    LiveState,
    active_state_for_session,
    can_rejoin,
    end_state,
    persist,
    registry,
)
from app.models import PracticeAttempt, User
from app.routers.interview import _find_owned_session

router = APIRouter(prefix="/live", tags=["live"])
request_handler = SmallWebRTCRequestHandler()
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


def _new_attempt(db: Session, session, user: User) -> LiveState:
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
    questions = [question.text for question in session.questions]
    state = LiveState(
        attempt_id=attempt.id,
        session_id=session.id,
        user_id=user.id,
        questions=questions,
        messages=[{
            "role": "system",
            "content": build_system_prompt(session.jd_text, session.candidate.resume_text or "", questions),
        }],
    )
    registry[attempt.id] = state
    persist(db, state)
    return state


def _resolve_state(db: Session, session, user: User) -> LiveState:
    now = time.monotonic()
    state = active_state_for_session(session.id)
    if state is not None and state.status == "waiting_rejoin" and not can_rejoin(state, now):
        end_state(state, "disconnected", now)
        persist(db, state)
        schedule_scoring(state.attempt_id)
        state = None
    if state is not None:
        if state.status == "live":
            raise HTTPException(status.HTTP_409_CONFLICT, "This interview is already open in another tab.")
        state.status = "live"  # rejoining; reserve it until the bot reports the connection
        return state
    if any(item.status in ("live", "waiting_rejoin") for item in registry.values()):
        raise HTTPException(status.HTTP_409_CONFLICT, "Another live interview is running on this server.")
    return _new_attempt(db, session, user)


@router.post("/sessions/{session_id}/offer")
async def offer(
    session_id: int,
    body: OfferRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    request = SmallWebRTCRequest(sdp=body.sdp, type=body.type, pc_id=body.pc_id, restart_pc=body.restart_pc)

    if body.pc_id and body.pc_id in _known_connections:
        return await request_handler.handle_web_request(request, _ignore_connection)

    if not session.questions:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This interview has no questions yet")
    state = _resolve_state(db, session, user)
    request.pc_id = None

    async def start_bot(connection) -> None:
        _known_connections[connection.pc_id] = state.attempt_id

        @connection.event_handler("closed")
        async def _forget(closed_connection) -> None:
            _known_connections.pop(closed_connection.pc_id, None)

        asyncio.get_running_loop().create_task(run_live_bot(connection, state))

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
