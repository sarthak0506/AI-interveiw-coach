"""Shared helpers for the live-interview unit tests (in-memory SQLite)."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app import models  # noqa: F401  (registers tables)
from app.models import Candidate, InterviewSession, PracticeAttempt, Question, User


def make_db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


def seed_session(db, questions=("Tell me about a project.", "Why this role?"), email="student@example.com"):
    user = User(email=email, hashed_password="x", full_name="Student")
    db.add(user)
    db.flush()
    candidate = Candidate(name="Student", email=email, resume_text="Built RAG APIs.")
    db.add(candidate)
    db.flush()
    session = InterviewSession(
        candidate_id=candidate.id, created_by=user.id, jd_text="Python AI engineer."
    )
    db.add(session)
    db.flush()
    for index, text in enumerate(questions):
        db.add(Question(session_id=session.id, text=text, order=index))
    db.commit()
    db.refresh(session)
    return user, session


def add_attempt(db, session, status="in_progress", number=1):
    attempt = PracticeAttempt(session_id=session.id, attempt_number=number, status=status)
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return attempt
