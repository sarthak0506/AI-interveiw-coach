# backend/app/models.py
import secrets
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    Float,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """Student account used to own interview practice sessions."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    sessions_created = relationship("InterviewSession", back_populates="created_by_user")
    practice_consent = relationship("PracticeConsent", back_populates="user", uselist=False)


class PracticeConsent(Base):
    __tablename__ = "practice_consents"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    consent_at = Column(DateTime(timezone=True), nullable=False)
    consent_version = Column(String, nullable=False)

    user = relationship("User", back_populates="practice_consent")


class Candidate(Base):
    __tablename__ = "candidates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    email = Column(String, index=True, nullable=False)
    resume_text = Column(Text, nullable=True)  # raw/parsed resume, keep simple for now
    created_at = Column(DateTime(timezone=True), default=utcnow)

    sessions = relationship("InterviewSession", back_populates="candidate")


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id"), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)

    jd_text = Column(Text, nullable=False)
    status = Column(String, default="draft")  # draft | invited | in_progress | completed
    tts_provider = Column(String, default="sarvam")  # "sarvam" | "supertonic"
    stt_provider = Column(String, default="sarvam")  # "whisper" | "seamless"
    invite_token = Column(String, unique=True, index=True, default=lambda: secrets.token_urlsafe(24))
    daily_room_url = Column(String, nullable=True)

    created_at = Column(DateTime(timezone=True), default=utcnow)

    candidate = relationship("Candidate", back_populates="sessions")
    created_by_user = relationship("User", back_populates="sessions_created")
    questions = relationship("Question", back_populates="session", order_by="Question.order")
    transcript_entries = relationship("Transcript", back_populates="session")
    assessment = relationship("SessionAssessment", back_populates="session", uselist=False)
    round = relationship("InterviewRound", back_populates="session", uselist=False)
    practice_attempts = relationship("PracticeAttempt", back_populates="session")
    invite_access = relationship("InviteAccess", back_populates="session", uselist=False)

    @property
    def round_type(self) -> str | None:
        return self.round.round_type if self.round else None

    @property
    def match_score(self) -> int | None:
        return self.assessment.match_score if self.assessment else None

    @property
    def match_report(self) -> dict | None:
        if not self.assessment:
            return None
        import json

        return json.loads(self.assessment.report_json)

    @property
    def invite_expires_at(self) -> datetime | None:
        return self.invite_access.expires_at if self.invite_access else None

    @property
    def invite_revoked(self) -> bool:
        return bool(self.invite_access and self.invite_access.revoked_at)


class Question(Base):
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("interview_sessions.id"), nullable=False)

    text = Column(Text, nullable=False)
    type = Column(String, default="behavioral")  # depth_probe | gap_check | behavioral
    order = Column(Integer, default=0)

    session = relationship("InterviewSession", back_populates="questions")


class Transcript(Base):
    __tablename__ = "transcripts"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("interview_sessions.id"), nullable=False)

    speaker = Column(String, nullable=False)  # "candidate" | "bot"
    text = Column(Text, nullable=False)
    timestamp = Column(DateTime(timezone=True), default=utcnow)

    session = relationship("InterviewSession", back_populates="transcript_entries")


class InterviewRound(Base):
    """Which interview round a practice session is for (screening, hr, technical, full)."""

    __tablename__ = "interview_rounds"

    session_id = Column(Integer, ForeignKey("interview_sessions.id"), primary_key=True)
    round_type = Column(String, nullable=False)

    session = relationship("InterviewSession", back_populates="round")


class SessionAssessment(Base):
    __tablename__ = "session_assessments"

    session_id = Column(Integer, ForeignKey("interview_sessions.id"), primary_key=True)
    match_score = Column(Integer, nullable=False)
    report_json = Column(Text, nullable=False)

    session = relationship("InterviewSession", back_populates="assessment")


class InviteAccess(Base):
    __tablename__ = "invite_access"

    session_id = Column(Integer, ForeignKey("interview_sessions.id"), primary_key=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    session = relationship("InterviewSession", back_populates="invite_access")


class PracticeAttempt(Base):
    __tablename__ = "practice_attempts"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("interview_sessions.id"), nullable=False, index=True)
    attempt_number = Column(Integer, nullable=False)
    current_question_index = Column(Integer, default=0, nullable=False)
    status = Column(String, default="in_progress", nullable=False)
    score = Column(Integer, nullable=True)
    report_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    session = relationship("InterviewSession", back_populates="practice_attempts")
    answers = relationship("PracticeAnswer", back_populates="attempt", order_by="PracticeAnswer.id")
    live = relationship("LiveInterview", back_populates="attempt", uselist=False)
    integrity_events = relationship("PracticeIntegrityEvent", order_by="PracticeIntegrityEvent.id")
    pending_follow_up = relationship("PracticeFollowUp", uselist=False, cascade="all, delete-orphan")


class PracticeFollowUp(Base):
    __tablename__ = "practice_follow_ups"

    attempt_id = Column(Integer, ForeignKey("practice_attempts.id"), primary_key=True)
    prompt = Column(Text, nullable=False)
    first_answer = Column(Text, nullable=False)


class PracticeIntegrityEvent(Base):
    __tablename__ = "practice_integrity_events"

    id = Column(Integer, primary_key=True)
    attempt_id = Column(Integer, ForeignKey("practice_attempts.id"), nullable=False, index=True)
    kind = Column(String(32), nullable=False)
    question_number = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    def as_dict(self):
        return {
            "kind": self.kind,
            "question_number": self.question_number,
            "created_at": self.created_at.replace(tzinfo=timezone.utc),
    }


class PracticeAnswer(Base):
    __tablename__ = "practice_answers"

    id = Column(Integer, primary_key=True, index=True)
    attempt_id = Column(Integer, ForeignKey("practice_attempts.id"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False)
    question_text = Column(Text, nullable=False)
    answer_text = Column(Text, nullable=False)
    score = Column(Integer, nullable=False)
    feedback_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    attempt = relationship("PracticeAttempt", back_populates="answers")


class LiveInterview(Base):
    """Live (voice/video) state for one practice attempt. Never stores video."""

    __tablename__ = "live_interviews"

    attempt_id = Column(Integer, ForeignKey("practice_attempts.id"), primary_key=True)
    status = Column(String, default="live", nullable=False)  # live | waiting_rejoin | ended
    started_at = Column(DateTime(timezone=True), default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    # completed | ended_by_student | time_up | disconnected
    ended_reason = Column(String, nullable=True)
    rejoin_deadline = Column(DateTime(timezone=True), nullable=True)
    active_seconds = Column(Float, default=0.0, nullable=False)
    question_index = Column(Integer, default=0, nullable=False)
    transcript_json = Column(Text, default="[]", nullable=False)
    integrity_json = Column(Text, default='{"counts": {}, "incidents": []}', nullable=False)

    attempt = relationship("PracticeAttempt", back_populates="live")
