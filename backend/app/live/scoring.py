"""Score a finished live interview from its saved transcript."""
import json
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.agents.coach import InterviewCoach, fallback_report
from app.agents.llm import get_llm
from app.live.state import TranscriptEntry
from app.models import LiveInterview, PracticeAnswer, PracticeAttempt

logger = logging.getLogger(__name__)


def group_answers(transcript: list[TranscriptEntry], questions: list[str]) -> list[dict]:
    """One answer per planned question the candidate spoke in, follow-ups included."""
    groups = []
    for index, question in enumerate(questions):
        segments: list[tuple[list[str], list[str]]] = []
        bot_lines: list[str] = []
        candidate_lines: list[str] = []
        for item in transcript:
            if item.q != index:
                continue
            if item.speaker == "bot":
                if candidate_lines:
                    segments.append((bot_lines, candidate_lines))
                    bot_lines, candidate_lines = [], []
                bot_lines.append(item.text)
            else:
                candidate_lines.append(item.text)
        if candidate_lines:
            segments.append((bot_lines, candidate_lines))
        if not segments:
            continue
        answer = " ".join(segments[0][1])
        for bot, candidate in segments[1:]:
            answer += f"\n\nFollow-up: {' '.join(bot)}\nAnswer: {' '.join(candidate)}"
        groups.append({"index": index, "question": question, "answer": answer})
    return groups


def stuck_attempt_ids(db: Session) -> list[int]:
    """Live attempts that ended but never finished scoring (e.g. the backend restarted)."""
    rows = (
        db.query(PracticeAttempt.id, PracticeAttempt.status, LiveInterview.status)
        .join(LiveInterview, LiveInterview.attempt_id == PracticeAttempt.id)
        .all()
    )
    return [
        attempt_id for attempt_id, attempt_status, live_status in rows
        if attempt_status == "scoring" or (attempt_status == "in_progress" and live_status == "ended")
    ]


def _empty_report(summary: str, prompt: str) -> dict:
    return {
        "score": None,
        "summary": summary,
        "strengths": [],
        "growth_areas": [],
        "next_steps": [],
        "practice_prompt": prompt,
    }


async def score_live_attempt(db: Session, attempt_id: int, coach: InterviewCoach | None = None) -> None:
    attempt = db.get(PracticeAttempt, attempt_id)
    # A late duplicate request must not re-score (and overwrite) a finished report.
    if attempt is None or attempt.live is None or attempt.status == "completed":
        return
    attempt.status = "scoring"
    db.commit()

    integrity = json.loads(attempt.live.integrity_json or '{"counts": {}, "incidents": []}')
    try:
        report = await _build_report(db, attempt, coach)
    except Exception:
        logger.exception("Scoring live attempt %s failed", attempt_id)
        report = _empty_report(
            "Your interview was saved, but it could not be scored right now.",
            "Start a new live interview when you are ready.",
        )
    report["integrity"] = integrity
    attempt.status = "completed"
    attempt.score = report["score"]
    attempt.report_json = json.dumps(report)
    attempt.completed_at = datetime.now(timezone.utc)
    db.commit()


async def _build_report(db: Session, attempt: PracticeAttempt, coach: InterviewCoach | None) -> dict:
    session = attempt.session
    questions = list(session.questions)
    transcript = [TranscriptEntry(**item) for item in json.loads(attempt.live.transcript_json or "[]")]
    groups = group_answers(transcript, [question.text for question in questions])
    if not groups:
        return _empty_report(
            "No answers were recorded in this interview.",
            "Start a new live interview when you are ready.",
        )

    coach = coach or InterviewCoach(get_llm())
    resume_text = session.candidate.resume_text or ""
    records = []
    for group in groups:
        try:
            feedback = await coach.evaluate_answer(session.jd_text, resume_text, group["question"], group["answer"])
        except Exception:
            logger.exception("Scoring one live answer failed")
            continue
        db.add(PracticeAnswer(
            attempt_id=attempt.id,
            question_id=questions[group["index"]].id,
            question_text=group["question"],
            answer_text=group["answer"],
            score=feedback["score"],
            feedback_json=json.dumps(feedback),
        ))
        records.append({
            "question": group["question"],
            "answer": group["answer"],
            "score": feedback["score"],
            "feedback": feedback,
        })
    db.flush()

    if not records:
        return _empty_report(
            "Your answers were recorded but could not be scored right now. Check the LLM configuration.",
            "Start a new live interview when you are ready.",
        )
    try:
        return await coach.summarize_attempt(session.jd_text, records)
    except Exception:
        return fallback_report(records)
