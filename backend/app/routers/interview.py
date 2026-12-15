import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from app.agents.coach import InterviewCoach, fallback_report
from app.agents.llm import get_llm
from app.agents.room import create_daily_room, create_daily_token
from app.agents.stt import get_stt
from app.agents.tts import get_tts
from app.deps import get_current_user, get_db
from app.invites import ensure_invite_active
from app.models import InterviewSession, PracticeAnswer, PracticeAttempt, PracticeFollowUp, PracticeIntegrityEvent, Question, User
from app.schemas import (
    InterviewSessionOut,
    PracticeAnswerCreate,
    PracticeIntegrityEventCreate,
    PracticeSpeechRequest,
    SessionDetailOut,
)

router = APIRouter(prefix="/interview", tags=["interview"])
MAX_AUDIO_BYTES = 15 * 1024 * 1024
SUPPORTED_AUDIO_SUFFIXES = {".webm", ".ogg", ".mp4", ".wav", ".mp3", ".mpeg"}


def _find_session(invite_token: str, db: Session) -> InterviewSession:
    session = (
        db.query(InterviewSession)
        .filter(InterviewSession.invite_token == invite_token)
        .first()
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Invalid or expired invite link")
    ensure_invite_active(session, db)
    return session


def _find_owned_session(session_id: int, db: Session, user: User) -> InterviewSession:
    session = (
        db.query(InterviewSession)
        .filter(
            InterviewSession.id == session_id,
            InterviewSession.created_by == user.id,
        )
        .first()
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Practice session not found")
    return session


def live_block(attempt: PracticeAttempt) -> dict | None:
    live = attempt.live
    if live is None:
        return None
    return {
        "status": live.status,
        "ended_reason": live.ended_reason,
        # SQLite drops the offset; the value was written as UTC.
        "rejoin_deadline": (
            (live.rejoin_deadline if live.rejoin_deadline.tzinfo else live.rejoin_deadline.replace(tzinfo=timezone.utc)).isoformat()
            if live.rejoin_deadline else None
        ),
        "transcript": json.loads(live.transcript_json or "[]"),
        "integrity": json.loads(live.integrity_json or '{"counts": {}, "incidents": []}'),
    }


def _attempt_result(attempt: PracticeAttempt, questions: list[Question]) -> dict:
    current_question = None
    if attempt.status == "in_progress" and attempt.current_question_index < len(questions):
        question = questions[attempt.current_question_index]
        follow_up = attempt.pending_follow_up
        current_question = {
            "id": question.id,
            "text": follow_up.prompt if follow_up else question.text,
            "follow_up": follow_up is not None,
        }
    return {
        "id": attempt.id,
        "attempt_number": attempt.attempt_number,
        "status": attempt.status,
        "current_question_index": attempt.current_question_index,
        "score": attempt.score,
        "report": json.loads(attempt.report_json) if attempt.report_json else None,
        "current_question": current_question,
        "live": live_block(attempt),
        "integrity_events": [event.as_dict() for event in attempt.integrity_events],
        "answers": [
            {
                "question": answer.question_text,
                "answer": answer.answer_text,
                "score": answer.score,
                "feedback": json.loads(answer.feedback_json),
            }
            for answer in attempt.answers
        ],
    }


@router.get("/{invite_token}", response_model=InterviewSessionOut)
def get_interview_by_token(invite_token: str, db: Session = Depends(get_db)):
    """
    Public endpoint — no auth. The candidate app hits this with the token
    from their invite link to load the JD + question list.
    """
    return _find_session(invite_token, db)


@router.get("/sessions/{session_id}", response_model=SessionDetailOut)
def get_practice_session(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _find_owned_session(session_id, db, user)


@router.post("/sessions/{session_id}/transcribe")
async def transcribe_practice_answer(
    session_id: int,
    audio: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in SUPPORTED_AUDIO_SUFFIXES or not (audio.content_type or "").startswith("audio/"):
        raise HTTPException(status_code=415, detail="Record audio in a supported browser format")
    audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="The audio recording was empty")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Keep recordings under 15 MB")

    try:
        transcription = await get_stt(session.stt_provider).transcribe(
            audio_bytes,
            filename=f"answer{suffix}",
            content_type=audio.content_type,
        )
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail="Transcription failed. Check STT provider configuration or type your answer instead.",
        ) from error
    if not transcription.strip():
        raise HTTPException(status_code=422, detail="No speech was detected. Try recording again or type your answer.")
    return {"transcription": transcription.strip()[:12000]}


@router.post("/sessions/{session_id}/speak")
async def speak_practice_prompt(
    session_id: int,
    payload: PracticeSpeechRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    try:
        audio_bytes = await get_tts(session.tts_provider).synthesize(payload.text.strip())
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail="Question audio is unavailable. You can continue reading the question on screen.",
        ) from error

    if audio_bytes.startswith(b"RIFF"):
        media_type = "audio/wav"
    elif audio_bytes.startswith(b"ID3") or (audio_bytes[:1] == b"\xff" and audio_bytes[1:2] in {b"\xfb", b"\xf3", b"\xf2"}):
        media_type = "audio/mpeg"
    else:
        media_type = "audio/wav" if session.tts_provider in {"sarvam", "supertonic"} else "application/octet-stream"
    return Response(content=audio_bytes, media_type=media_type)


@router.get("/sessions/{session_id}/attempts")
def list_practice_attempts(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    questions = list(session.questions)
    attempts = (
        db.query(PracticeAttempt)
        .filter(PracticeAttempt.session_id == session.id)
        .order_by(PracticeAttempt.attempt_number.desc())
        .all()
    )
    return [_attempt_result(attempt, questions) for attempt in attempts]


@router.post("/sessions/{session_id}/attempts")
def start_practice_attempt(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    questions = list(session.questions)
    if not questions:
        raise HTTPException(status_code=400, detail="This interview has no questions yet")

    latest_attempt = (
        db.query(PracticeAttempt)
        .filter(PracticeAttempt.session_id == session.id)
        .order_by(PracticeAttempt.attempt_number.desc())
        .first()
    )
    if latest_attempt and latest_attempt.status == "in_progress":
        return _attempt_result(latest_attempt, questions)

    attempt = PracticeAttempt(
        session_id=session.id,
        attempt_number=(latest_attempt.attempt_number + 1) if latest_attempt else 1,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return _attempt_result(attempt, questions)


@router.post("/sessions/{session_id}/attempts/{attempt_id}/integrity", status_code=201)
def record_integrity_event(
    session_id: int,
    attempt_id: int,
    payload: PracticeIntegrityEventCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    attempt = db.query(PracticeAttempt).filter_by(id=attempt_id, session_id=session.id).first()
    if attempt is None:
        raise HTTPException(status_code=404, detail="Practice attempt not found")
    if attempt.status != "in_progress" or len(attempt.integrity_events) >= 200:
        raise HTTPException(status_code=409, detail="This round is no longer accepting integrity events")
    event = PracticeIntegrityEvent(
        attempt_id=attempt.id,
        kind=payload.kind,
        question_number=attempt.current_question_index + 1,
    )
    db.add(event)
    db.commit()
    return event.as_dict()


@router.post("/sessions/{session_id}/attempts/{attempt_id}/answers")
async def submit_practice_answer(
    session_id: int,
    attempt_id: int,
    payload: PracticeAnswerCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)
    attempt = (
        db.query(PracticeAttempt)
        .filter(
            PracticeAttempt.id == attempt_id,
            PracticeAttempt.session_id == session.id,
        )
        .first()
    )
    if attempt is None:
        raise HTTPException(status_code=404, detail="Practice attempt not found")
    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="This practice attempt is already complete")

    answer_text = payload.answer.strip()
    if not answer_text:
        raise HTTPException(status_code=422, detail="Write an answer before continuing")

    questions = list(session.questions)
    question_index = attempt.current_question_index
    if question_index >= len(questions):
        raise HTTPException(status_code=409, detail="This attempt has no unanswered questions")
    question = questions[question_index]
    follow_up = attempt.pending_follow_up
    if payload.follow_up != (follow_up is not None):
        raise HTTPException(status_code=409, detail="The interview turn changed. Reload this interview before answering.")
    if follow_up:
        answer_text = (
            f"Initial answer: {follow_up.first_answer}\n\n"
            f"Follow-up question: {follow_up.prompt}\n"
            f"Follow-up answer: {answer_text}"
        )
    resume_text = session.candidate.resume_text or ""

    try:
        coach = InterviewCoach(get_llm())
        feedback = await coach.evaluate_answer(
            session.jd_text,
            resume_text,
            question.text,
            answer_text,
        )
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail="Could not score this answer. Check the LLM configuration and try again.",
        ) from error

    prompt = feedback.pop("follow_up_question")
    if not follow_up and min(feedback["rubric"][key]["score"] for key in ("relevance", "evidence")) < 6:
        attempt.pending_follow_up = PracticeFollowUp(
            prompt=prompt or "Could you give a specific example or explain your reasoning in more detail?",
            first_answer=answer_text,
        )
        db.commit()
        return {"follow_up": True, "attempt": _attempt_result(attempt, questions)}

    attempt.pending_follow_up = None
    previous_answers = list(attempt.answers)
    answer = PracticeAnswer(
        attempt_id=attempt.id,
        question_id=question.id,
        question_text=question.text,
        answer_text=answer_text,
        score=feedback["score"],
        feedback_json=json.dumps(feedback),
    )
    attempt.answers.append(answer)
    attempt.current_question_index = question_index + 1

    if attempt.current_question_index < len(questions):
        db.commit()
        db.refresh(attempt)
        return {
            "evaluation": feedback,
            "completed": False,
            "saved_answer": {"question": answer.question_text, "answer": answer.answer_text, "feedback": feedback},
            "question": {
                "id": questions[attempt.current_question_index].id,
                "text": questions[attempt.current_question_index].text,
            },
            "question_index": attempt.current_question_index,
            "question_count": len(questions),
        }

    saved_answers = previous_answers + [answer]
    answer_records = [
        {
            "question": item.question_text,
            "answer": item.answer_text,
            "score": item.score,
            "feedback": json.loads(item.feedback_json),
        }
        for item in saved_answers
    ]
    try:
        report = await coach.summarize_attempt(session.jd_text, answer_records)
    except Exception:
        report = fallback_report(answer_records)

    attempt.status = "completed"
    attempt.score = report["score"]
    attempt.report_json = json.dumps(report)
    attempt.completed_at = datetime.now(timezone.utc)
    db.commit()
    return {
        "evaluation": feedback,
        "completed": True,
        "report": report,
        "attempt": _attempt_result(attempt, questions),
    }


@router.post("/sessions/{session_id}/join")
async def join_interview(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = _find_owned_session(session_id, db, user)

    if session.daily_room_url is None:
        session.daily_room_url = await create_daily_room(session.id)
        db.commit()
        db.refresh(session)

    room_name = urlparse(session.daily_room_url).path.rstrip("/").split("/")[-1]
    token = await create_daily_token(room_name, is_owner=False)

    return {"room_url": session.daily_room_url, "token": token}
