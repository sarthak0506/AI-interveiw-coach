import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.agents.coach import InterviewCoach
from app.agents.documents import extract_document_text
from app.agents.llm import get_llm
from app.config import settings
from app.deps import get_current_user, get_db
from app.invites import create_invite_access, get_or_create_invite_access
from app.models import InterviewSession, Candidate, InviteAccess, Question, SessionAssessment, User, utcnow
from app.schemas import SessionCreate, SessionOut, QuestionCreate, QuestionOut

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("/analyze")
async def analyze_documents(
    job_description: UploadFile | None = File(None),
    jd_text: str = Form("", max_length=30000),
    resume: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not settings.llm_api_key:
        raise HTTPException(status_code=503, detail="LLM_API_KEY is not configured")

    jd_text = jd_text.strip()
    if not jd_text and job_description is not None:
        jd_text = await extract_document_text(job_description)
    if len(jd_text) < 40:
        raise HTTPException(status_code=422, detail="Paste a job description of at least 40 characters or upload a job description file.")
    resume_text = await extract_document_text(resume)
    try:
        assessment = await InterviewCoach(get_llm()).analyze_documents(jd_text, resume_text)
    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail="Document analysis failed. Check the LLM configuration and try again.",
        ) from error

    return {
        "jd_text": jd_text,
        "resume_text": resume_text,
        "assessment": assessment,
    }


@router.post("", response_model=SessionOut)
def create_session(
    payload: SessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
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
    db.commit()
    db.refresh(session)
    if payload.assessment:
        assessment_data = payload.assessment
        report = {
            key: assessment_data.get(key)
            for key in ("summary", "strengths", "gaps", "study_plan")
        }
        db.add(SessionAssessment(
            session_id=session.id,
            match_score=max(0, min(100, int(assessment_data.get("score", 0)))),
            report_json=json.dumps(report),
        ))
        db.commit()
        db.refresh(session)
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
