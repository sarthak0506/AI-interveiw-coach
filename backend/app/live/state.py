"""Interview state that outlives a single WebRTC connection (so students can rejoin).

Times passed as `now` are `time.monotonic()` seconds; tests pass their own.
"""
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

from sqlalchemy.orm import Session

from app.config import settings
from app.live.integrity import AlertEvent, IncidentTracker
from app.models import LiveInterview


@dataclass
class TranscriptEntry:
    speaker: Literal["bot", "candidate"]
    text: str
    t: float
    q: int


@dataclass
class LiveState:
    attempt_id: int
    session_id: int
    user_id: int
    questions: list[str]
    client_id: str | None = None
    question_index: int = 0
    follow_ups: int = 0
    idle_checkins: int = 0
    messages: list[dict] = field(default_factory=list)
    transcript: list[TranscriptEntry] = field(default_factory=list)
    tracker: IncidentTracker = field(default_factory=IncidentTracker)
    status: str = "live"  # live | waiting_rejoin | ended
    ended_reason: str | None = None
    active_seconds: float = 0.0
    connected_since: float | None = None
    rejoin_deadline: float | None = None
    pending_alerts: list[AlertEvent] = field(default_factory=list)
    last_video_frame_at: float | None = None
    recovery_pending_until: float | None = None


registry: dict[int, LiveState] = {}


def active_state_for_session(session_id: int) -> LiveState | None:
    for state in registry.values():
        if state.session_id == session_id and state.status != "ended":
            return state
    return None


def elapsed(state: LiveState, now: float) -> float:
    running = now - state.connected_since if state.connected_since is not None else 0.0
    return state.active_seconds + running


def time_cap(state: LiveState) -> float:
    return min(settings.live_seconds_per_question * len(state.questions), settings.live_max_seconds)


def _stop_clock(state: LiveState, now: float) -> None:
    if state.connected_since is not None:
        state.active_seconds += now - state.connected_since
        state.connected_since = None


def mark_connected(state: LiveState, now: float) -> None:
    state.status = "live"
    state.connected_since = now
    state.rejoin_deadline = None


def mark_disconnected(state: LiveState, now: float) -> AlertEvent | None:
    _stop_clock(state, now)
    if state.ended_reason is not None:
        state.status = "ended"
        return None
    state.status = "waiting_rejoin"
    state.rejoin_deadline = now + settings.live_rejoin_seconds
    event = state.tracker.record_left_call(round(elapsed(state, now), 2))
    state.pending_alerts.append(event)
    return event


def end_state(state: LiveState, reason: str, now: float) -> None:
    """End the interview; the first recorded reason wins."""
    _stop_clock(state, now)
    if state.ended_reason is None:
        state.ended_reason = reason
    state.status = "ended"
    state.rejoin_deadline = None


def can_rejoin(state: LiveState, now: float) -> bool:
    return (
        state.status == "waiting_rejoin"
        and state.rejoin_deadline is not None
        and now <= state.rejoin_deadline
    )


def expired_states(now: float) -> list[LiveState]:
    return [
        state for state in registry.values()
        if state.status == "waiting_rejoin" and state.rejoin_deadline is not None and now > state.rejoin_deadline
    ]


def persist(db: Session, state: LiveState, now: float | None = None) -> None:
    now = time.monotonic() if now is None else now
    row = db.get(LiveInterview, state.attempt_id)
    if row is None:
        row = LiveInterview(attempt_id=state.attempt_id)
        db.add(row)
    wall_now = datetime.now(timezone.utc)
    row.status = state.status
    row.ended_reason = state.ended_reason
    if state.status == "ended" and row.ended_at is None:
        row.ended_at = wall_now
    row.rejoin_deadline = (
        wall_now + timedelta(seconds=state.rejoin_deadline - now)
        if state.rejoin_deadline is not None else None
    )
    row.active_seconds = round(elapsed(state, now), 2)
    row.question_index = state.question_index
    row.transcript_json = json.dumps([asdict(entry) for entry in state.transcript])
    row.integrity_json = json.dumps(state.tracker.to_json())
    db.commit()


def end_orphaned_rows(db: Session) -> list[int]:
    """Live rows left open by a backend restart cannot be resumed; end them."""
    rows = db.query(LiveInterview).filter(LiveInterview.status != "ended").all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.status = "ended"
        row.ended_reason = row.ended_reason or "disconnected"
        row.ended_at = row.ended_at or now
        row.rejoin_deadline = None
    db.commit()
    return [row.attempt_id for row in rows]
