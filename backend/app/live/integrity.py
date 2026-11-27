"""Turns camera observations and browser signals into counted cheating incidents.

Pure logic: no I/O, no clocks. Callers pass `t`, seconds since the interview
started, so behaviour is deterministic and testable.
"""
from collections import deque
from dataclasses import asdict, dataclass
from typing import Literal

from app.config import settings as app_settings

ALERT_MESSAGES = {
    "phone_detected": "Phone detected — please put it away.",
    "multiple_people": "Another person is visible.",
    "no_face": "We can't see your face.",
    "looking_away": "Please keep your eyes on the screen.",
    "tab_switch": "You left the interview window.",
    "camera_off": "Your camera is off.",
    "left_call": "You left the call.",
}
SPOKEN_INCIDENTS = {"phone_detected", "multiple_people"}


@dataclass
class FrameObservation:
    face_count: int
    person_count: int
    phone_conf: float
    looking_away: bool


@dataclass
class Incident:
    type: str
    start: float
    duration: float | None = None


@dataclass
class AlertEvent:
    incident: str
    message: str
    counts: dict[str, int]
    speak: bool


class IncidentTracker:
    """Counts one incident per episode.

    A camera condition must hold continuously for its threshold before an
    episode opens; the episode closes once the condition has been false for
    `live_episode_end_seconds`.
    """

    def __init__(self, settings=app_settings) -> None:
        self._settings = settings
        self._counts: dict[str, int] = {}
        self._incidents: list[Incident] = []
        self._phone_window: deque[bool] = deque(maxlen=3)
        self._condition_since: dict[str, float] = {}
        self._clear_since: dict[str, float] = {}
        self._open: dict[str, Incident] = {}
        self._last_spoken: dict[str, float] = {}

    @property
    def counts(self) -> dict[str, int]:
        return dict(self._counts)

    @property
    def incidents(self) -> list[Incident]:
        return list(self._incidents)

    def observe(self, t: float, obs: FrameObservation) -> list[AlertEvent]:
        s = self._settings
        self._phone_window.append(obs.phone_conf >= s.live_phone_conf)
        conditions = (
            ("phone_detected", sum(self._phone_window) >= 2, 0.0),
            ("multiple_people", obs.face_count >= 2 or obs.person_count >= 2, s.live_multi_people_seconds),
            ("no_face", obs.face_count == 0, s.live_no_face_seconds),
            ("looking_away", obs.face_count == 1 and obs.looking_away, s.live_look_away_seconds),
        )
        events = []
        for kind, active, threshold in conditions:
            event = self._update(kind, active, t, threshold)
            if event:
                events.append(event)
        return events

    def client_signal(
        self, t: float, kind: Literal["tab_switch", "camera_off"], active: bool
    ) -> list[AlertEvent]:
        if active:
            if kind in self._open:
                return []
            return [self._open_incident(kind, t, start=t)]
        incident = self._open.pop(kind, None)
        if incident is not None:
            incident.duration = round(t - incident.start, 2)
        return []

    def record_left_call(self, t: float) -> AlertEvent:
        return self._open_incident("left_call", t, start=t, keep_open=False)

    def to_json(self) -> dict:
        return {"counts": dict(self._counts), "incidents": [asdict(item) for item in self._incidents]}

    @classmethod
    def from_json(cls, data: dict, settings=app_settings) -> "IncidentTracker":
        tracker = cls(settings)
        tracker._counts = dict(data.get("counts", {}))
        tracker._incidents = [Incident(**item) for item in data.get("incidents", [])]
        return tracker

    def _update(self, kind: str, active: bool, t: float, threshold: float) -> AlertEvent | None:
        if active:
            self._clear_since.pop(kind, None)
            if kind in self._open:
                return None
            since = self._condition_since.setdefault(kind, t)
            if t - since >= threshold:
                return self._open_incident(kind, t, start=since)
            return None

        self._condition_since.pop(kind, None)
        incident = self._open.get(kind)
        if incident is not None:
            clear = self._clear_since.setdefault(kind, t)
            if t - clear >= self._settings.live_episode_end_seconds:
                incident.duration = round(clear - incident.start, 2)
                del self._open[kind]
                del self._clear_since[kind]
        return None

    def _open_incident(self, kind: str, t: float, start: float, keep_open: bool = True) -> AlertEvent:
        incident = Incident(type=kind, start=round(start, 2))
        self._incidents.append(incident)
        if keep_open:
            self._open[kind] = incident
        self._counts[kind] = self._counts.get(kind, 0) + 1
        speak = False
        if kind in SPOKEN_INCIDENTS:
            last = self._last_spoken.get(kind)
            if last is None or t - last >= self._settings.live_nudge_cooldown_seconds:
                speak = True
                self._last_spoken[kind] = t
        return AlertEvent(incident=kind, message=ALERT_MESSAGES[kind], counts=dict(self._counts), speak=speak)
