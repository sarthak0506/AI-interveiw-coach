# Live Interview Room — Design

Date: 2026-11-27
Status: draft, awaiting approval

## Intent

Today a student "practices" by reading a question, recording or typing an
answer, and pressing **Submit answer**. It feels like a form, not an interview.

The student wants it to feel like a real one-on-one interview with a person:
a video call (Google Meet style) where an AI interviewer speaks, listens,
reacts to what the student actually said, asks follow-up questions, and moves
on when the answer is good enough. Both sides are transcribed live as
subtitles. Because the student is being assessed, cheating is watched for
through the camera (phone visible, eyes/head off screen, someone else present)
and each incident is counted and flagged on screen as it happens.

Question generation (resume + JD → planned questions) stays as it is.

## Goals

1. **Meet-style call screen.** Dark full-window call layout:
   student camera large on the left; on the right, the AI interviewer tile
   on top and the live transcript (both speakers) below; subtitles along the
   bottom of the video; a control bar at the bottom.
2. **Human-like conversation.** The interviewer greets the student, introduces
   itself, asks the planned questions one at a time, gives short natural
   acknowledgements, asks up to two follow-ups per question when an answer is
   vague, shallow or inconsistent, re-phrases when the student misunderstood,
   and closes the interview politely. No typing and no submit button: the
   student just talks.
3. **Natural turn-taking.** The bot does not jump in when the student pauses to
   think, does reply promptly once they have finished, and stops talking if the
   student interrupts it.
4. **Live subtitles.** The student's words appear while they speak (word by
   word when Sarvam streaming is available); the interviewer's words appear as
   it speaks. Every finished line lands in the transcript panel.
5. **Cheating detection, counted and shown.** Phone in view, more than one
   person, no face, looking away for too long, switching browser tab/window,
   camera turned off. Each incident shows an on-screen alert and increments a
   visible counter. The interviewer also says something out loud for a phone
   or a second person.
6. **Report after the call.** The existing per-question rubric scoring and
   round summary, plus a new **Integrity** section (count per incident type,
   with time stamps) and the full transcript.

## Non-goals

- Multi-party calls, human interviewers joining, screen sharing.
- Recording or storing video or audio.
- Hosted call services (Daily.co); `agents/room.py` stays unused.
- Changing question generation or the scoring rubric.
- Running on a phone or deploying publicly (local machine first; see
  Constraints → networking).
- A vision-language model watching the live video (too slow on this CPU; see
  Approaches).

## Anti-goals (would be a failure even if it technically works)

- The bot cuts the student off at every pause, or talks over them.
- The bot takes so long to answer (more than ~3 s after the student stops) that
  it feels like a form again.
- Alerts fire constantly while the student is simply thinking or glancing at
  their notes for a moment; a student who looks down for one second must not
  be flagged.
- Video frames or images of the student are saved anywhere.
- The interviewer gives scores or coaching mid-interview (that belongs to the
  report), or reads out the question list.

## Constraints

- **Hardware:** this laptop has an Intel i5-6200U (2 physical cores, 4
  threads), 23 GB RAM, Intel HD 520, no usable GPU. Everything that runs
  locally must be CPU-friendly. The design assumes **one live interview at a
  time** on this machine.
- **Providers already configured:** Gemini (`LLM_API_KEY`, model
  `gemini-3.8-flash`), Sarvam (`SARVAM_API_KEY`, STT `saaras:v3`, TTS
  `bulbul:v3` voice `shubh`), local Faster-Whisper `small` and Piper
  `en_US-lessac-medium` in `backend/models/`. Sarvam may run out of credits;
  local models must take over.
- **One command:** `./run.sh` must still install and start everything
  (backend, frontend, model downloads) on a fresh clone.
- **Python 3.12** in `backend/venv`. Pipecat 1.17.0 requires ≥3.11. The repo
  pins `fastapi==0.115.0`, `pydantic==2.9.2`, `faster-whisper==1.2.1`,
  `piper-tts==1.4.1`, `av==15.1.0`; Pipecat's extras may need different
  versions. The local Whisper and Piper models must keep working after any
  bump, since they are the live fallback.
- **Database:** tables are created with `Base.metadata.create_all`; there is no
  Alembic. New tables are created automatically, new columns on existing
  tables are not. Store new data in new tables.
- **Networking:** Pipecat's built-in peer-to-peer WebRTC (SmallWebRTC) works
  on localhost with no TURN server. Running across networks later will need
  STUN/TURN; out of scope now.
- **Licensing:** Ultralytics YOLO models are AGPL-3.0. Fine for personal or
  open-source use; a closed commercial product needs an Ultralytics licence or
  a swap to an Apache-licensed detector (MediaPipe EfficientDet). Isolate the
  detector behind one small interface so it can be swapped.
- **Privacy:** existing consent covers practice data. The pre-join screen must
  say plainly what the camera checks look for and that only counts and
  times are kept, never video.

## Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | **Pipecat pipeline over SmallWebRTC**: Sarvam streaming STT (Whisper backup) → Gemini → Sarvam TTS (Piper backup), Silero VAD + Smart Turn v3, YOLO + face checks on the server from the WebRTC video | Keeps the providers already set up and the Indian-English voice; full control of question flow; vision counted server-side so the student can't switch it off. Uses Sarvam STT credits continuously; Whisper backup gives sentence-at-a-time captions with ~1–3 s lag on this CPU | **Chosen** by the user |
| B | Pipecat + Gemini Live (speech-to-speech, can also see video) | Fastest and most natural, but loses the Sarvam voice, harder to keep to the question plan, consumes Gemini Live quota, preview models change often; YOLO still needed for reliable counting | Rejected |
| C | Raw WebRTC without Pipecat | Would mean hand-building VAD, turn detection, interruption and streaming captions | Rejected |
| — | Browser-only (Web Speech API captions, YOLO/MediaPipe in the browser) | Light on the server, but Chrome-only captions sent to Google, checks can be disabled by the student | Superseded when the user asked for Pipecat/WebRTC |
| — | Vision-language model (e.g. Pipecat's Moondream, Gemini vision) watching live video | Several seconds per frame on this CPU or an API call per frame | Rejected for live use; could later double-check a flagged snapshot |

## The design

### Flow the student sees

1. On the practice page, **Start live interview** opens
   `/practice/:sessionId/live`.
2. **Pre-join screen** (like Meet's "Ready to join?"): camera preview, mic level
   meter, device pickers, the integrity notice, and **Join interview**.
   Camera and mic permission are required to join. There is **no typing
   fallback**: if there is no camera/mic, permission is denied, or the call
   cannot connect, the screen shows a clear error with how to fix it (allow
   camera/mic in the browser, check the device, retry) and the student cannot
   start until it works.
3. **Call screen** (sketch):

```
┌──────────────────────────────────────────────┬─────────────────────┐
│ ● 12:41   Question 2 of 6        Alerts: 2   │                     │
│                                              │   AI Interviewer    │
│                                              │   (avatar, ring     │
│            Student camera (large)            │    pulses when      │
│                                              │    it speaks)       │
│  ┌────────────────────────────────────────┐  ├─────────────────────┤
│  │ ⚠ Phone detected — please put it away   │  │ Transcript          │
│  └────────────────────────────────────────┘  │ Interviewer: Can you│
│                                              │  walk me through... │
│     ┌────────────────────────────────────┐   │ You: Sure, at my    │
│     │ You: so we used a RAG pipeline wi… │   │  internship we...   │
│     └────────────────────────────────────┘   │ (auto-scrolls)      │
├──────────────────────────────────────────────┴─────────────────────┤
│            [ Mic ]   [ Camera ]   [ CC ]   [ End interview ]       │
└────────────────────────────────────────────────────────────────────┘
```

   - Subtitles show whoever is speaking now (student's live/interim text, or
     the interviewer's text as it is spoken) and fade ~3 s after speech stops.
   - The alert banner sits over the video for ~4 s; the counter in the top bar
     stays.
   - Muting the mic is allowed (the bot waits). Turning the camera off is
     allowed but counts as a `camera_off` incident while it is off.
4. **Dropped call:** if the connection drops (refresh, network blip, tab
   crash), the student has **2 minutes to rejoin**. Reopening the live page
   reconnects to the same interview; the interviewer says something like
   "Welcome back — we were on…" and continues at the same planned question.
   Each drop counts as a `left_call` incident. The interview clock pauses
   while disconnected. After 2 minutes without a rejoin the interview ends
   with reason `disconnected` and is scored on what was answered.
5. **End:** the interviewer closes the interview (or the student clicks
   **End interview**). The screen shows "Scoring your interview…", then the
   report: existing rubric + summary + Integrity section + full transcript.

### Conversation behaviour

- Opening: short greeting, says it is an AI interviewer for this role, roughly
  how long it takes, invites the student to speak naturally (reuse the spirit of
  `INTRO_PROMPT` in `agents/prompts/judge_prompt.py`).
- Then the planned questions from the session, in order.
- After each answer the interviewer decides, as `InterviewerAgent` does today:
  follow up (vague/shallow/inconsistent), clarify (misunderstood), or move on.
  At most **2 follow-ups per planned question**.
- Replies are spoken English, short (1–3 sentences), no markdown, no scores, no
  coaching, never reveals the question plan.
- If the student is silent ~10 s after a question, the interviewer gently
  checks in ("Take your time — want me to repeat the question?").
- Time cap: about 4 minutes per planned question, 30 minutes maximum; when time
  is up the interviewer wraps up.
- Progress is tracked on the server, not inferred from text: the LLM calls tools
  such as `next_question` and `end_interview`, and the server keeps the current
  question index and follow-up count. That state labels every transcript line
  with the planned question it belongs to, which scoring uses later.
  (Pipecat Flows is an acceptable alternative way to implement this; builder's
  call.)

### Backend

- **Signalling endpoint** (new router, e.g. `routers/live.py`):
  authenticated SmallWebRTC offer/answer (and ICE patch) for a session the user
  owns. Starting a live interview creates a new `PracticeAttempt`; an
  in-progress typed attempt for the same session is marked `abandoned`.
- **One Pipecat pipeline per connection**, run as an asyncio task in the
  FastAPI process:
  `transport.input → RTVI → STT → user aggregator (Silero VAD + LocalSmartTurnAnalyzerV3) → Gemini LLM (with tools) → TTS → transport.output → assistant aggregator`,
  plus a vision branch that consumes the incoming video frames.
- **STT:** Sarvam streaming (`SarvamSTTService`, interim results on), failing
  over to local Whisper (Pipecat `WhisperSTTService` or a wrapper around the
  existing `local_speech.py` model so it is not loaded twice).
- **TTS:** Sarvam (`SarvamTTSService`, `bulbul:v3`, `shubh`), failing over to
  Piper using the existing downloaded voice.
- **LLM:** Gemini via Pipecat's Google service with the configured model.
  System prompt carries JD, resume, ordered questions and the behaviour rules
  above; JD and resume are treated as untrusted quoted data (as in `coach.py`).
- **Proctoring processor:** samples ~1–2 frames per second off the event loop
  (worker thread), runs:
  - YOLO11n (ONNX via onnxruntime) for COCO class `cell phone`, confidence ≥ 0.5,
    confirmed in 2 of the last 3 samples; also counts `person` boxes.
  - MediaPipe Face Landmarker: face count, head yaw/pitch from the facial
    transformation matrix, iris position.
  Incident rules (all thresholds in `config.py`):

  | Incident | Starts when | Alert text |
  |---|---|---|
  | `phone_detected` | phone confirmed | "Phone detected — please put it away." |
  | `multiple_people` | 2+ faces or 2+ persons for ≥ 2 s | "Another person is visible." |
  | `no_face` | no face for ≥ 3 s | "We can't see your face." |
  | `looking_away` | yaw > ~25° or pitch > ~20° or eyes off-centre for ≥ 3 s | "Please keep your eyes on the screen." |
  | `tab_switch` | browser reports page hidden / window blurred | "You left the interview window." |
  | `camera_off` | video track muted/ended | "Your camera is off." |
  | `left_call` | WebRTC connection dropped (counted on rejoin or expiry) | "You left the call." (shown on rejoin) |

  One incident per episode; an episode ends after ~2 s of normal state, so one
  long look away is one count, not dozens. Each incident is sent to the browser
  immediately as an RTVI server message (`{type, message, counts}`).
  For `phone_detected` and `multiple_people` the interviewer also says a short
  line, at most once per 60 s per type, between its own sentences.
  No frames are written to disk or the database.
- **Browser-side signals** (`tab_switch`, `camera_off`) arrive as RTVI client
  messages and go through the same counter.
- **CPU budget and local-fallback mode.** With Sarvam up, only Silero, Smart
  Turn, YOLO, MediaPipe and video decoding run locally, and the ~3 s reply
  target applies. When Sarvam STT/TTS fail over to Whisper/Piper:
  - Whisper keeps the `small` model (scoring reads these transcripts, so
    accuracy wins over speed), transcribing each short VAD segment as the
    student pauses rather than the whole answer at the end, so only the last
    segment is on the critical path.
  - Vision drops to 1 frame per second and skips a sample while a Whisper or
    Piper job is running; incident timers use wall-clock time so a skipped
    sample does not reset an episode.
  - The reply target relaxes to ~5 s; the interviewer tile shows a "thinking"
    state so the wait reads as a pause, not a freeze.
  - Everything stays in the one uvicorn process; no separate vision process.
- **Interview state lives outside the call.** Because of rejoin, the
  conversation context (LLM messages), current question index, follow-up
  count, timers, incident counters/episodes and transcript live in an
  in-memory registry keyed by attempt id, not inside the per-connection
  pipeline task. A new connection for an attempt that is still inside its
  rejoin window builds a fresh pipeline from that state. The state is also
  written to `live_interviews` as it changes, so if the backend restarts
  mid-interview the transcript and counts survive; on startup any
  `live_interviews` row still marked in progress is ended as `disconnected`
  and scored. Scoring starts only when the interview ends (completed, ended by
  student, time up, or rejoin window expired).
- **Persistence (new tables):**
  - `live_interviews`: 1:1 with `practice_attempts`; started/ended times,
    end reason (`completed`, `ended_by_student`, `disconnected`, `time_up`),
    transcript JSON (speaker, text, time offset, planned-question index),
    integrity JSON (counts + incident list with type, start offset, duration).
- **Scoring after the call:** when the interview ends, a background task groups the
  transcript by planned question, builds one answer per question (main answer
  plus the follow-up questions and answers), runs the existing
  `InterviewCoach.evaluate_answer` per question and `summarize_attempt`, saves
  `PracticeAnswer` rows and the attempt report, and marks the attempt
  `completed`. Unanswered questions are skipped, not scored zero. The
  frontend polls the attempt until it is complete. Integrity counts are shown
  next to the score and **do not change the rubric score**.
- **Models:** a prepare step (extend `prepare_speech.py` or add
  `prepare_vision.py`, called from `run.sh`) puts YOLO11n ONNX and the
  MediaPipe `face_landmarker.task` into `backend/models/` (git-ignored), from
  official Ultralytics / Google sources.

### Frontend

- Packages: `@pipecat-ai/client-js`, `@pipecat-ai/client-react`,
  `@pipecat-ai/small-webrtc-transport`.
- New `LiveInterviewPage` (pre-join + call + scoring/report states), routed at
  `/practice/:sessionId/live`. Report reuses the existing `RubricFeedback` /
  `InsightList` components (move them to a shared file).
- The typed question screen is **removed** from the frontend: `PracticePage`
  shows the session overview, history and **Start live interview** (or
  **Rejoin interview** while a live round is inside its rejoin window);
  reports from past typed rounds still display. The backend typed-practice
  endpoints may stay for now but nothing in the UI calls them. README text
  promising a typing fallback is updated.
- JWT is sent with the signalling request.
- `visibilitychange` / `blur` and camera-track state are reported to the bot.

## What the user decided

- Live, human-like one-on-one interview for students, Meet-style layout,
  interviewer + transcript on the right, live subtitles for both speakers at
  the bottom.
- Follow-up questions driven by the student's answers.
- Cheating is detected via the camera (YOLO for phones, gaze for eyes off
  screen), counted, and alerted on screen.
- Built on Pipecat over WebRTC, approach A (cascaded pipeline with the existing
  Sarvam / Gemini / local providers).
- No typing fallback: camera and mic are mandatory; the student is blocked
  with fix-it instructions until they work. The old typed screen is removed.
- A dropped call can be rejoined within 2 minutes, continuing at the same
  question; each drop is counted as a `left_call` incident.

## Calls made by Claude (open to correction)

- Server-side vision rather than in-browser, because the video already
  reaches the server over WebRTC and counts can't be switched off client-side.
- MediaPipe Face Landmarker for faces/gaze alongside YOLO.
- Tab-switch and camera-off added as incident types.
- Integrity counts shown separately; they do not lower the rubric score; the
  interview is never ended automatically for incidents.
- Spoken nudges only for phone and second person, rate-limited.
- Max 2 follow-ups per question (matches existing `InterviewerAgent`).
- ~4 min per question, 30 min cap, ~10 s silence check-in.
- New tables instead of new columns (no migrations in this repo).
- One live interview at a time; in local-fallback mode Whisper stays `small`,
  vision is throttled, and the reply target relaxes to ~5 s.
- Groq LLM fallback is used if configured (same as the rest of the app);
  `live_interviews` rows are included in account export and deletion.
- Interview clock pauses while disconnected; a backend restart mid-interview
  ends it as `disconnected` and scores it.

## Left to the builder

- Exact Pipecat 1.17 APIs (failover switching, RTVI message names, Smart Turn
  params), dependency version resolution, how the YOLO ONNX file is produced
  from official weights, threshold tuning, visual styling details, and the
  test strategy.
