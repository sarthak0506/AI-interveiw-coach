# AI Interview Coach

Real-time AI voice interview system, built phase by phase.

## Layout

```
backend/
  app/
    config.py            # settings, loaded from .env
    database.py          # SQLAlchemy engine/session
    models.py            # User, InterviewSession, Question
    schemas.py           # Pydantic request/response shapes
    auth.py              # password hashing + JWT helpers
    deps.py              # shared FastAPI dependencies
    main.py              # FastAPI app entrypoint
    routers/
      auth.py            # /auth/register, /auth/login, /auth/me
      sessions.py        # /sessions — students create their own practice plans
      interview.py       # private practice, speech, reports, and legacy invite preview
    agents/              # interview AI logic
      llm.py             # LLM client (Gemini primary, Groq fallback)
      interviewer_agent.py  # follow-up vs. next-question decision loop
      stt.py             # speech-to-text (Whisper/Seamless local, Groq fallback)
      tts.py             # text-to-speech (Supertonic/Sarvam, ElevenLabs fallback)
      room.py            # Daily.co room + token creation
      prompts/
  test_llm_interviewer.py  # manual script: exercises the LLM + agent loop
  test_tts_comparison.py   # manual script: benchmarks Supertonic vs. Sarvam
frontend/
  hr-portal/             # unified student login, preparation, practice (port 5174)
  candidate-app/         # redirects old links to the unified student workspace
docker-compose.yml       # Postgres 16 for local dev
```

## Prerequisites

- Python 3.11+
- Node 18+
- Postgres — either via Docker Compose below, or use SQLite for zero setup

## Quick start

On macOS or Linux, run the app and local speech models with:

```bash
./run.sh
```

The script creates the Python virtual environment and keeps backend dependencies
in sync on each run. The local backend `.env` uses SQLite, so Docker is not required.
Add provider API keys to `backend/.env` to enable AI voice features.

## 1. Database

With Docker (Postgres on host port **5433**, matching `.env.example`):

```bash
docker compose up -d
```

No Docker? Skip it and point `DATABASE_URL` at SQLite in your `.env`:

```
DATABASE_URL=sqlite:///./dev.db
```

Tables are auto-created on API startup (`Base.metadata.create_all`) — there is
no Alembic yet.

## 2. Backend

```powershell
cd backend
python -m venv venv
venv\Scripts\activate          # source venv/bin/activate on macOS/Linux
pip install -r requirements.txt -r requirements-local.txt
copy .env.example .env         # cp on macOS/Linux — then set JWT_SECRET
python prepare_speech.py      # download local Whisper and Piper models
python prepare_vision.py       # download local YOLO and MediaPipe models
uvicorn app.main:app --reload
```

API on http://localhost:8001, interactive docs at http://localhost:8001/docs.

Set a real `JWT_SECRET` in `.env` before doing anything beyond local poking.
Authentication and manually supplied practice sessions work without provider
keys. Resume analysis, AI question drafting, live interviewer responses, and
scoring require `LLM_API_KEY`. Local Whisper and Piper provide speech
recognition and playback without speech API keys; `SARVAM_API_KEY` enables the
cloud speech providers with local failover.

## 3. Student workspace

The student workspace is the single frontend. It reads `VITE_API_URL` from
`frontend/hr-portal/.env` (defaults documented in `.env.example`).

```bash
cd frontend/hr-portal
npm ci
cp .env.example .env
npm run dev                    # http://localhost:5174
```

`npm run build` emits to `dist/`; `npm run preview` serves that build.

## Resume-based practice

Create one student account and sign in to the student workspace. Accept the
practice-data consent during registration. Upload a text-based PDF, DOCX, or TXT
job description and resume (8 MB maximum each). The Gemini model configured by `LLM_API_KEY`
estimates role alignment, highlights strengths and learning gaps, and drafts
editable interview questions. Create the session to get a candidate invite
link.

The student practices in a **live interview room** (Google Meet style): their
camera on the left, the AI interviewer and a live transcript on the right, and
subtitles for both speakers along the bottom. The interviewer greets them, asks
the planned questions by voice, listens, asks up to two follow-up questions when
an answer is vague, and moves on when it is complete. There is nothing to type.
A working camera and microphone are required; a dropped call can be rejoined
within 2 minutes and continues at the same question. After the call, each answer
receives a score and coaching notes; the final report gives next steps, an
**Integrity** section, and the full transcript, and additional rounds are saved
so the student can compare progress. Session data is scoped to the
account. Students can export or delete their account and practice data. Scores
are educational estimates, not hiring decisions.

Each answer is scored on role relevance, specific evidence, answer structure,
and clarity. Each dimension is scored from 0 to 10 and weighted equally in the
overall practice score. The report shows the evidence notes for each dimension
so students can see what informed the score and what to try next.

## Manual test scripts

Run from `backend/` with the venv active — these hit live APIs and need the
matching keys in `.env`:

```bash
python test_llm_interviewer.py    # needs LLM_API_KEY / FALLBACK_API_KEY
python test_tts_comparison.py     # needs a local Supertonic server + SARVAM_API_KEY
```

## Phases

1. **Phase 0** (done): repo scaffold, database models, and authentication
2. **Phase 1** (done): one student workspace, consent, account-scoped practice data,
  export, and deletion
3. **Phase 2** (done): transparent educational rubric, evidence notes, and
  dimension-level progress across practice rounds
4. **Phase 3** (done): live voice/video interview room (Pipecat over WebRTC)
  with follow-up questions, live subtitles, integrity checks, and rejoin
5. **Phase 4**: scheduling and study-plan reminders
6. **Phase 5**: optional instructor sharing and cohort progress tools

## Personal Gemini + Sarvam setup

Set `LLM_API_KEY` (Gemini) and `SARVAM_API_KEY` in `backend/.env`.
Keep keys on the backend; `.env` is ignored by Git. Restart the API after editing keys.
The default Gemini model is `gemini-3.8-flash`. Live sessions use local Whisper and
Piper by default for a faster start. Set `LIVE_SPEECH_MODE=sarvam` to use Sarvam for
speech recognition (`saaras:v3`) and playback (`bulbul:v3`, voice `shubh`), with
local speech as fallback. Groq LLM fallback runs only if `FALLBACK_API_KEY` is set.

Upload a resume and either paste a job description or upload a JD file, then
click **Generate questions with AI**. Pasted text takes precedence over the JD
file. Review the generated questions and create the practice interview.
Local speech needs no API key after downloading the models. Provider free tiers/credits are account-dependent and limited; the app does not
purchase credits or enforce a provider-side spending cap.

## One-command local voice practice

Run `./run.sh` from this folder. On the first run it installs the backend and
speech dependencies and downloads Faster-Whisper small and Piper's
`en_US-lessac-medium` English voice to `backend/models/` (ignored by Git).
Subsequent starts reuse the installed dependencies and downloaded models.
Speech runs inside the backend process, so no extra speech server is needed.
The script starts the API and frontend, verifies they respond, and stops both
when you press Ctrl+C. It refuses occupied ports without stopping other apps.
Logs are in `.runtime/backend.log` and `.runtime/frontend.log`.

Defaults in `backend/.env`:

```dotenv
API_PORT=8001
FRONTEND_PORT=5174
LOCAL_MODELS_DIR=models
LOCAL_STT_MODEL=small
LOCAL_STT_LANGUAGE=en
LOCAL_TTS_VOICE=en_US-lessac-medium
LOCAL_SPEECH_THREADS=2
LIVE_SPEECH_MODE=local
```

Visit http://localhost:5174. Upload a resume, paste the JD, generate questions,
create the interview, then click **Start live interview**, allow the camera and
microphone, and click **Join interview**. Use Chrome, Edge, or Firefox.
AI generation/scoring still uses Gemini (`LLM_API_KEY`); local speech does not
replace the LLM. Live interviews use local Piper/Whisper by default so joining
doesn't wait for a cloud speech connection. Set `LIVE_SPEECH_MODE=sarvam` to use
Sarvam first with local speech fallback; `SARVAM_API_KEY` is required for that mode.
No Groq/ElevenLabs speech fallback is used. A configured Groq LLM fallback is
independent of speech.

The local voice speaks English. Whisper defaults to English recognition for
English interviews; set `LOCAL_STT_LANGUAGE=` for automatic language detection.
This CPU setup prioritizes practical resource usage; longer recordings can take
noticeable time to transcribe. Accuracy depends on microphone quality, accent,
and background noise. Larger Whisper models can be selected in `.env`, but need
more disk space, memory, and processing time. Restart the script after changes.

Gemini requests time out after `LLM_TIMEOUT_SECONDS` (25 seconds by default).
If `FALLBACK_API_KEY` is set, the configured Groq model is used on failure; the
default fallback is `openai/gpt-oss-20b`. Neither speech model needs these keys.

## Live interview room

The live interview runs as a [Pipecat](https://github.com/pipecat-ai/pipecat)
pipeline inside the backend, connected to the browser with Pipecat's built-in
peer-to-peer WebRTC (no Daily.co account needed on localhost):

```
mic/camera ──WebRTC──▶ Silero VAD + Smart Turn ─▶ Sarvam streaming STT (Whisper backup)
                                             ─▶ Gemini (asks, follows up, moves on)
                                             ─▶ Sarvam voice (Piper backup) ──WebRTC──▶ speaker
camera frames (1–2 fps) ─▶ YOLO11n (phone, people) + MediaPipe Face Landmarker (face, gaze)
                        ─▶ on-screen alerts + counts in the report
```

- **Turn-taking:** Smart Turn waits through thinking pauses; the student can
  interrupt the interviewer.
- **Integrity checks:** phone visible, another person, face not visible, looking
  away for 3+ seconds, leaving the browser tab, camera off, and leaving the
  call. Each episode counts once, shows an alert, and appears in the report.
  Counts never change the score. Only counts and times are stored, never video
  or images. Thresholds are `LIVE_*` settings in `backend/app/config.py`.
- **Models:** `./run.sh` downloads `yolo11n.onnx` (Ultralytics) and
  `face_landmarker.task` (Google MediaPipe) into `backend/models/vision/`.
  Ultralytics YOLO is AGPL-3.0: fine for personal or open-source use; a closed
  commercial product needs an Ultralytics licence or a swap to an
  Apache-licensed detector (the detector lives behind `VisionAnalyzer` in
  `backend/app/live/vision.py`).
- **Limits:** one live interview at a time on this machine. Across networks
  (not localhost) WebRTC will need STUN/TURN servers, which are not configured.
- **Tests:** `cd backend && venv/bin/python -m unittest test_live_*` and
  `cd frontend/hr-portal && npm test`.

## Power BI Embedded analytics

The student workspace includes an optional `/analytics` report page. The backend
uses a Microsoft Entra service principal to request a short-lived Power BI embed
token for the authenticated student. Set `POWERBI_TENANT_ID`, `POWERBI_CLIENT_ID`,
`POWERBI_CLIENT_SECRET`, `POWERBI_WORKSPACE_ID`, and `POWERBI_REPORT_ID` in
`backend/.env`; the default RLS role name is `StudentAccess`. Never put the client
secret in a `VITE_` variable or browser code.

Before enabling it, register the service principal, allow it to use Power BI APIs
in the tenant settings, add it to the report workspace, and create/publish a report
and semantic model. The model must define the configured RLS role and filter its
student key against the effective username sent by the app (`User.id`). Use
aggregate practice metrics for the report; avoid importing resumes and raw
transcripts. The sample database configuration is local SQLite, so a deployed
Power BI service needs a reachable reporting source or an intentional data sync.
Production embedding requires Power BI Embedded/Fabric capacity. Do not use
"Publish to web" for student data because it makes reports public.
