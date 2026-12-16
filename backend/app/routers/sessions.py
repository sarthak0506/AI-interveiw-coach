import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
import httpx
from sqlalchemy.orm import Session

from app.agents.coach import ROUNDS, InterviewCoach, normalize_skills
from app.agents.documents import extract_document_text
from app.agents.llm import LLMFallbackFailed, get_llm
from app.config import settings
from app.deps import get_current_user, get_db
from app.invites import create_invite_access, get_or_create_invite_access
from app.models import InterviewRound, InterviewSession, Candidate, InviteAccess, PracticeAttempt, Question, SessionAssessment, User, utcnow
from app.schemas import SessionCreate, SessionOut, QuestionCreate, QuestionOut

router = APIRouter(prefix="/sessions", tags=["sessions"])
logger = logging.getLogger(__name__)


def _provider_problem(error: Exception, provider: str, key_name: str, model_name: str) -> str:
    """One clause saying what went wrong with one provider, naming its .env setting."""
    if isinstance(error, httpx.TimeoutException):
        return f"{provider} did not respond in time"
    if isinstance(error, httpx.ConnectError):
        return f"the backend could not reach {provider}"
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status == 401:
            return f"{provider} rejected {key_name}"
        if status == 403:
            return f"{provider} denied access for {key_name}"
        if status == 404:
            return f"{provider} could not find the model set in {model_name}"
        if status == 429:
            return f"{provider} hit its quota or rate limit"
        if status >= 500:
            return f"{provider} is temporarily unavailable"
        return f"{provider} rejected the request (HTTP {status})"
    if isinstance(error, RuntimeError) and "not configured" in str(error):
        return f"{key_name} is not configured"
    if isinstance(error, RuntimeError) and "no answer" in str(error).lower():
        return f"{provider} returned no answer"
    return f"{provider} failed"


def _fallback_failed_error(error: LLMFallbackFailed) -> tuple[int, str]:
    primary, fallback = error.primary_error, error.fallback_error
    first = _provider_problem(primary, "Gemini", "LLM_API_KEY", "LLM_MODEL")
    second = _provider_problem(fallback, "the Groq fallback", "FALLBACK_API_KEY", "FALLBACK_MODEL")

    def status_of(item: Exception) -> int | None:
        return item.response.status_code if isinstance(item, httpx.HTTPStatusError) else None

    advice = []
    if status_of(primary) in (401, 403):
        advice.append("Check LLM_API_KEY in backend/.env.")
    if status_of(primary) == 404:
        advice.append("Check LLM_MODEL in backend/.env.")
    if status_of(fallback) in (401, 403):
        advice.append("Check FALLBACK_API_KEY in backend/.env, or leave it empty to turn the fallback off.")
    if status_of(fallback) == 404:
        advice.append("Check FALLBACK_MODEL in backend/.env.")
    if not advice:
        advice.append("Please try again shortly.")
    both_slow = isinstance(primary, httpx.TimeoutException) and isinstance(fallback, httpx.TimeoutException)
    sentence = f"{first[0].upper()}{first[1:]}, and {second}."
    return (504 if both_slow else 502), " ".join([sentence, *advice])


def _document_analysis_error(error: Exception) -> tuple[int, str]:
    """Return a user-safe hint for common provider and model response failures."""
    if isinstance(error, LLMFallbackFailed):
        return _fallback_failed_error(error)
    if isinstance(error, httpx.TimeoutException):
        return 504, "The AI provider took too long to respond. Please try again."
    if isinstance(error, httpx.ConnectError):
        return 502, "The backend could not reach the AI provider. Check backend outbound network or proxy/firewall settings and try again."
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        hints = {
            400: "The AI provider rejected this request. Try shorter or simpler document text.",
            401: "The AI provider rejected LLM_API_KEY. Check the key in backend/.env.",
            403: "The AI provider denied this request. Check the API key permissions and project access.",
            404: "The configured AI model was not found. Check LLM_MODEL in backend/.env.",
            429: "The AI provider quota or rate limit was reached. Check its quota and try again later.",
        }
        if status >= 500:
            return 502, "The AI provider is temporarily unavailable. Please try again shortly."
        return 502, hints.get(status, f"The AI provider rejected this request (HTTP {status}).")
    if isinstance(error, (json.JSONDecodeError, ValueError)):
        return 502, "The AI provider returned an unexpected response. Please try again."
    if isinstance(error, RuntimeError) and "no answer" in str(error).lower():
        return 502, "The AI provider returned no answer for these documents. Try shorter or simpler document text."
    return 502, "Document analysis failed unexpectedly. Please try again. If it continues, check the backend logs."


@router.post("/analyze")
async def analyze_documents(
    job_description: UploadFile | None = File(None),
    jd_text: str = Form("", max_length=30000),
    resume: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    round_type: str = Form("technical"),
):
    if round_type not in ROUNDS:
        raise HTTPException(status_code=422, detail="Choose a valid interview round: screening, hr, technical or full.")
    if not settings.llm_api_key:
        raise HTTPException(status_code=503, detail="LLM_API_KEY is not configured")

    jd_text = jd_text.strip()
    if not jd_text and job_description is not None:
        jd_text = await extract_document_text(job_description)
    if len(jd_text) < 40:
        raise HTTPException(status_code=422, detail="Paste a job description of at least 40 characters or upload a job description file.")
    resume_text = await extract_document_text(resume)
    try:
        assessment = await InterviewCoach(get_llm()).analyze_documents(jd_text, resume_text, round_type)
    except Exception as error:
        status_code, detail = _document_analysis_error(error)
        if isinstance(error, LLMFallbackFailed):
            logger.error("Document analysis failed on both providers: %s", detail)
        elif isinstance(error, httpx.HTTPStatusError):
            logger.error("Document analysis provider returned HTTP %s", error.response.status_code)
        else:
            logger.error("Document analysis failed (%s)", type(error).__name__)
        raise HTTPException(status_code=status_code, detail=detail) from error

    return {
        "jd_text": jd_text,
        "resume_text": resume_text,
        "assessment": assessment,
    }


@router.post("/start")
async def start_document_interview(
    job_description: UploadFile = File(...),
    resume: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await analyze_documents(job_description, resume, db, current_user, round_type="technical")
    session = _create_session(SessionCreate(**result), db, current_user)
    db.add_all([
        Question(session_id=session.id, order=index, **question)
        for index, question in enumerate(result["assessment"]["questions"])
    ])
    db.add(PracticeAttempt(session_id=session.id, attempt_number=1))
    db.commit()
    return {"id": session.id}


@router.post("", response_model=SessionOut)
def create_session(
    payload: SessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = _create_session(payload, db, current_user)
    db.commit()
    db.refresh(session)
    return session


def _create_session(payload: SessionCreate, db: Session, current_user: User) -> InterviewSession:
    candidate = (
        db.query(Candidate)
        .join(InterviewSession, Candidate.id == InterviewSession.candidate_id)
        .filter(
            Candidate.email == current_user.email,
            InterviewSession.created_by == current_user.id,
        )
        .first()
    )
    if candidate is None:
        candidate = Candidate(
            name=current_user.full_name,
            email=current_user.email,
            resume_text=payload.resume_text,
        )
        db.add(candidate)
        db.flush()
    elif payload.resume_text:
        candidate.resume_text = payload.resume_text

    session = InterviewSession(
        candidate_id=candidate.id,
        created_by=current_user.id,
        jd_text=payload.jd_text,
        tts_provider=payload.tts_provider,
        stt_provider=payload.stt_provider,
    )
    db.add(session)
    db.flush()
    db.add(create_invite_access(session.id))
    if payload.round_type:
        db.add(InterviewRound(session_id=session.id, round_type=payload.round_type))
    if payload.assessment:
        assessment_data = payload.assessment
        report = {
            key: assessment_data.get(key)
            for key in ("summary", "strengths", "gaps", "study_plan")
        }
        report["skills"] = normalize_skills(assessment_data.get("skills"))
        db.add(SessionAssessment(
            session_id=session.id,
            match_score=max(0, min(100, int(assessment_data.get("score", 0)))),
            report_json=json.dumps(report),
        ))
    return session


@router.post("/{session_id}/questions", response_model=QuestionOut)
def add_question(
    session_id: int,
    payload: QuestionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(InterviewSession)
        .filter(
            InterviewSession.id == session_id,
            InterviewSession.created_by == current_user.id,
        )
        .first()
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    order = payload.order
    if order is None:
        order = db.query(Question).filter(Question.session_id == session_id).count()

    question = Question(
        session_id=session_id,
        text=payload.text,
        type=payload.type,
        order=order,
    )
    db.add(question)
    db.commit()
    db.refresh(question)
    return question


@router.post("/{session_id}/revoke-invite")
def revoke_invite(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(InterviewSession)
        .filter(
            InterviewSession.id == session_id,
            InterviewSession.created_by == current_user.id,
        )
        .first()
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    access = session.invite_access
    if access is None:
        access = get_or_create_invite_access(session, db)
    if access.revoked_at is None:
        access.revoked_at = utcnow()
        db.commit()
    return {"revoked": True}


@router.get("", response_model=list[SessionOut])
def list_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sessions = (
        db.query(InterviewSession)
        .filter(InterviewSession.created_by == current_user.id)
        .order_by(InterviewSession.created_at.desc())
        .all()
    )
    initialized_access = False
    for session in sessions:
        if session.invite_access is None:
            get_or_create_invite_access(session, db)
            initialized_access = True
    if initialized_access:
        db.commit()
    return sessions
