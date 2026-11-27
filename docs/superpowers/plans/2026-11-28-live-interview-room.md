# Live Interview Room Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the typed practice screen with a Google-Meet-style live voice/video interview driven by a Pipecat bot over WebRTC, with live subtitles, follow-up questions, server-side cheating detection, rejoin, and an after-call report.

**Architecture:** One Pipecat pipeline per WebRTC connection runs inside the FastAPI process (`backend/app/live/`). Interview state (question index, transcript, incidents, clock) lives in an in-memory registry keyed by attempt id and is mirrored to a new `live_interviews` table, so a dropped call can rejoin within 2 minutes. A proctor processor samples the incoming video at 1–2 fps and runs YOLO11n (ONNX) + MediaPipe Face Landmarker in a worker thread; incidents go to the browser as RTVI server messages. The React page uses `@pipecat-ai/client-react` with `SmallWebRTCTransport`.

**Tech Stack:** Python 3.12, FastAPI 0.115, SQLAlchemy 2, `pipecat-ai[webrtc,sarvam,google,whisper,piper]==1.17.0`, onnxruntime, `mediapipe==1.2.3`, opencv-python-headless (via aiortc extra); React 18 + Vite 6, `@pipecat-ai/client-js@1.18.0`, `@pipecat-ai/client-react@1.12.0`, `@pipecat-ai/small-webrtc-transport@1.11.4`, vitest.

**Spec:** `docs/superpowers/specs/2026-11-27-live-interview-room-design.md`

## Global Constraints

- Hardware: i5-6200U, 2 cores / 4 threads, no GPU. One live interview at a time; a second concurrent offer gets HTTP 409.
- `./run.sh` must install and start everything on a fresh clone, including vision model download.
- Python tests use stdlib `unittest` (repo pattern), files at `backend/test_live_*.py`, run from `backend/` with `venv/bin/python -m unittest <module> -v`. Frontend tests use vitest (`npm test`).
- No new columns on existing tables; new data goes in the new `live_interviews` table (`create_all`, no Alembic).
- Never write video frames or images to disk or the database.
- Providers: Sarvam STT model `settings.sarvam_stt_model` (fallback `saarika:v2.5` only if Sarvam streaming rejects it), language `en-IN`; Sarvam TTS `bulbul:v3` voice `shubh`; Gemini `settings.llm_model`; fallbacks local Whisper `small` (reuse the already-loaded model from `app/agents/local_speech.py`) and Piper `en_US-lessac-medium` from `backend/models/piper/`.
- Interview rules: ≤ 2 follow-ups per planned question; time cap `min(240 × question_count, 1800)` seconds of connected time; silence check-in after 10 s, at most 2 per question; rejoin window 120 s; clock pauses while disconnected.
- Incident thresholds (all in `config.py`): phone conf ≥ 0.5 confirmed in 2 of last 3 samples; multiple people ≥ 2 s; no face ≥ 3 s; looking away ≥ 3 s (yaw > 25°, pitch > 20°, or any `eyeLook*` blendshape ≥ 0.55); an episode ends after 2 s normal; spoken nudge only for `phone_detected` / `multiple_people`, ≤ 1 per 60 s per type.
- Alert copy (exact): phone_detected "Phone detected — please put it away."; multiple_people "Another person is visible."; no_face "We can't see your face."; looking_away "Please keep your eyes on the screen."; tab_switch "You left the interview window."; camera_off "Your camera is off."; left_call "You left the call."
- Integrity counts never change the rubric score; the interview is never auto-ended for incidents.
- Model files from official sources only: `https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11n.onnx` and `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`, saved under `backend/models/vision/` (git-ignored).
- Do not commit unless the user has approved committing for this run (see Execution notes).

## Review Focus

1. **Student pauses to think mid-answer** ("hmm… let me think") → the bot must not reply until Smart Turn says the turn is complete. Pinned in Task 8 (`test_turn_detection_uses_smart_turn`).
2. **Brief glance away or face flicker (< 3 s), or one long look away** → zero incidents for the glance, exactly one for the long look. Pinned in Task 3.
3. **Page refresh mid-interview** → reopening within 120 s resumes the same attempt at the same question and records exactly one `left_call`; a second simultaneous connection is refused. Pinned in Tasks 5 and 9.
4. **Student ends the call before answering anything** → attempt completes with `score = None`, a report that says no answers were recorded, integrity still shown, no LLM call, and the UI renders it. Pinned in Tasks 6 and 11.
5. **Sarvam fails mid-call (credits exhausted)** → STT and TTS fail over to Whisper/Piper without dropping the call. Pinned in Task 8 (`test_speech_services_fail_over`).

---

### Task 1: Dependencies and vision model download

**Files:**
- Modify: `backend/requirements.txt`
- Create: `backend/prepare_vision.py`
- Modify: `run.sh` (call `prepare_vision.py` right after `prepare_speech.py`; include nothing new in the deps hash beyond the two requirements files)
- Modify: `backend/app/config.py` (add `vision_models_dir: str = "models/vision"`)
- Test: `backend/test_live_setup.py`

**Interfaces:**
- Produces: `prepare_vision.yolo_path() -> Path`, `prepare_vision.face_landmarker_path() -> Path` (both under `settings.vision_models_dir` resolved like `local_speech.model_root()`).

- [ ] **Step 1: Write the failing test** `test_live_setup.py`:
  - `test_pipecat_pieces_import`: imports `SmallWebRTCRequestHandler`, `SarvamSTTService`, `SarvamTTSService`, `GoogleLLMService`, `WhisperSTTService`, `PiperTTSService`, `SileroVADAnalyzer`, `LocalSmartTurnAnalyzerV3`, `ServiceSwitcher`, `ServiceSwitcherStrategyFailover` and `mediapipe.tasks.python.vision.FaceLandmarker` without error.
  - `test_yolo_model_loads`: `onnxruntime.InferenceSession(yolo_path())` has one input of shape `[1, 3, 640, 640]` and output shape `[1, 84, 8400]`.
  - `test_face_landmarker_loads`: creating a `FaceLandmarker` from `face_landmarker_path()` with `output_face_blendshapes=True`, `output_facial_transformation_matrixes=True`, `num_faces=2` succeeds.
- [ ] **Step 2: Run** `cd backend && venv/bin/python -m unittest test_live_setup -v` → FAIL (ImportError on pipecat).
- [ ] **Step 3: Bump requirements:** `pydantic==2.10.6` (Pipecat needs ≥ 2.10.6), add `pipecat-ai[webrtc,sarvam,google,whisper,piper]==1.17.0` and `mediapipe==1.2.3`. Keep `faster-whisper==1.2.1`, `piper-tts==1.4.1`; adjust `av` only if `aiortc` refuses 15.1.0. Install with `venv/bin/python -m pip install -r requirements.txt -r requirements-local.txt`, then `venv/bin/python -m pip check` must print "No broken requirements." Do **not** install the `local-smart-turn` extra (it pulls torch); Smart Turn v3 ships its ONNX in core.
- [ ] **Step 4: Write `prepare_vision.py`** in the style of `prepare_speech.py`: download each file only if missing (stream to a temp file, then rename), then load both once to validate; print `Vision models are ready.`
- [ ] **Step 5: Run** `venv/bin/python prepare_vision.py && venv/bin/python -m unittest test_live_setup -v` → PASS. Also run `venv/bin/python -m unittest test_personal_setup test_coach_rubric -v` → still PASS (existing speech/LLM wiring survived the bumps).
- [ ] **Step 6: Commit** `feat(live): add pipecat and vision model setup`.

---

### Task 2: LiveInterview table, attempt payload, export/delete

**Files:**
- Modify: `backend/app/models.py` (new `LiveInterview`; `PracticeAttempt.live = relationship("LiveInterview", uselist=False, back_populates="attempt")`)
- Modify: `backend/app/config.py` (all `live_*` settings below)
- Modify: `backend/app/routers/interview.py` (`_attempt_result` adds `"live"`)
- Modify: `backend/app/routers/auth.py` (export includes `live`; delete removes `LiveInterview` rows before attempts)
- Test: `backend/test_live_models.py`

**Interfaces:**
- Produces: `LiveInterview` columns: `attempt_id` (PK, FK `practice_attempts.id`), `status` (`live` | `waiting_rejoin` | `ended`), `started_at`, `ended_at` (nullable), `ended_reason` (nullable: `completed` | `ended_by_student` | `time_up` | `disconnected`), `rejoin_deadline` (nullable datetime), `active_seconds` (float, default 0), `question_index` (int), `transcript_json` (Text, default `"[]"`), `integrity_json` (Text, default `'{"counts": {}, "incidents": []}'`).
- Produces: `_attempt_result(...)["live"]` = `None` or `{"status", "ended_reason", "rejoin_deadline" (ISO str|None), "transcript": list, "integrity": dict}`.
- Produces settings: `live_rejoin_seconds=120`, `live_seconds_per_question=240`, `live_max_seconds=1800`, `live_idle_seconds=10`, `live_max_idle_checkins=2`, `live_max_follow_ups=2`, `live_vision_fps=2`, `live_vision_fps_fallback=1`, `live_phone_conf=0.5`, `live_multi_people_seconds=2.0`, `live_no_face_seconds=3.0`, `live_look_away_seconds=3.0`, `live_episode_end_seconds=2.0`, `live_yaw_degrees=25.0`, `live_pitch_degrees=20.0`, `live_gaze_blendshape=0.55`, `live_nudge_cooldown_seconds=60.0`.
- New attempt statuses used later: `scoring`, `abandoned` (column is a free string; no schema change).

- [ ] **Step 1: Failing tests** (in-memory SQLite engine + `Base.metadata.create_all`):
  - `test_attempt_result_includes_live_block`: an attempt with a `LiveInterview` whose `transcript_json='[{"speaker":"bot","text":"Hi","t":0.5,"q":0}]'` → `_attempt_result(attempt, [])["live"]["transcript"][0]["text"] == "Hi"`; an attempt without one → `["live"] is None`.
  - `test_delete_account_removes_live_rows`: after `DELETE /auth/me` (dependency overrides as in `test_personal_setup.py`), `db.query(LiveInterview).count() == 0`.
  - `test_export_includes_live_block`: `/auth/me/export` attempt entries contain key `live`.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_models -v` → FAIL.
- [ ] **Step 3: Implement** model, settings, `_attempt_result` extension, export/delete changes.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): add live interview table and attempt payload`.

---

### Task 3: Incident tracker (pure logic)

**Files:**
- Create: `backend/app/live/__init__.py`, `backend/app/live/integrity.py`
- Test: `backend/test_live_integrity.py`

**Interfaces:**
- Produces:
  - `@dataclass FrameObservation: face_count: int; person_count: int; phone_conf: float; looking_away: bool`
  - `@dataclass Incident: type: str; start: float; duration: float | None = None` (seconds since interview start)
  - `@dataclass AlertEvent: incident: str; message: str; counts: dict[str, int]; speak: bool`
  - `ALERT_MESSAGES: dict[str, str]` (exact copy from Global Constraints)
  - `class IncidentTracker(settings=app.config.settings)`: `observe(t: float, obs: FrameObservation) -> list[AlertEvent]`; `client_signal(t: float, kind: Literal["tab_switch","camera_off"], active: bool) -> list[AlertEvent]`; `record_left_call(t: float) -> AlertEvent`; `counts -> dict[str,int]`; `incidents -> list[Incident]`; `to_json() -> dict` (`{"counts":…, "incidents":[asdict…]}`); `@classmethod from_json(data) -> IncidentTracker`.
- Rule: a condition must hold continuously for its threshold (wall-clock `t`, not sample count) to open an episode; the episode closes after `live_episode_end_seconds` of the condition being false; closing fills `duration`. `speak` is true only for `phone_detected`/`multiple_people` and only if ≥ `live_nudge_cooldown_seconds` since that type last spoke. `looking_away` is only evaluated when `face_count == 1`. Phone confirmation: ≥ 2 of the last 3 observations have `phone_conf >= live_phone_conf`.

- [ ] **Step 1: Failing tests:**
  - `test_short_glance_not_counted`: looking_away true at t=0,0.5,…,2.5 then false → `counts.get("looking_away", 0) == 0`.
  - `test_long_look_counts_once`: looking_away true from t=0 to t=10 every 0.5 s → exactly one event, emitted at the first `t >= 3.0`; `counts["looking_away"] == 1`.
  - `test_episode_closes_and_reopens`: true 0–5 s, false 5–8 s, true 8–12 s → `counts["looking_away"] == 2`; first incident `duration` ≈ 5.0 ± 0.5.
  - `test_phone_needs_two_of_three`: phone_conf sequence 0.9, 0.1, 0.1, 0.9, 0.8 → one `phone_detected` event, at the 5th sample; `event.speak is True`.
  - `test_nudge_cooldown`: two phone episodes 30 s apart → second event `speak is False`; a third 70 s after the first → `speak is True`.
  - `test_no_face_and_multi_people`: face_count 0 for 3.5 s → `no_face`; face_count 2 for 2.5 s → `multiple_people`.
  - `test_client_signals_and_left_call`: `client_signal(t, "tab_switch", True)` → event with message "You left the interview window."; `record_left_call(t).message == "You left the call."`.
  - `test_json_round_trip`: `IncidentTracker.from_json(t.to_json()).counts == t.counts`.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_integrity -v` → FAIL.
- [ ] **Step 3: Implement** `integrity.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): add incident tracker`.

---

### Task 4: Vision analysis (YOLO + MediaPipe)

**Files:**
- Create: `backend/app/live/vision.py`
- Test: `backend/test_live_vision.py`

**Interfaces:**
- Consumes: `FrameObservation` (Task 3), `prepare_vision.yolo_path()/face_landmarker_path()` (Task 1; move the two path helpers into `vision.py` and have `prepare_vision.py` import them).
- Produces:
  - `parse_yolo_output(output: np.ndarray, conf: float, iou: float = 0.45) -> tuple[float, int]` → `(max phone (class 67) confidence, person (class 0) box count after NMS at conf)`; input shape `(1, 84, 8400)`, rows 0–3 are `cx, cy, w, h`, rows 4–83 class scores.
  - `head_pose_degrees(matrix: np.ndarray) -> tuple[float, float]` → `(yaw, pitch)` in degrees from a 4×4 facial transformation matrix (rotation part).
  - `class VisionAnalyzer: __init__(self, settings=settings)`, `analyze(rgb: np.ndarray) -> FrameObservation` (letterbox to 640, run YOLO; run FaceLandmarker in IMAGE mode; `looking_away` = |yaw| > `live_yaw_degrees` or |pitch| > `live_pitch_degrees` or any `eyeLook*` blendshape ≥ `live_gaze_blendshape`, evaluated on the first face only). Detector is behind this one class so it can be swapped for an Apache-licensed one later.

- [ ] **Step 1: Failing tests:**
  - `test_parse_yolo_phone_and_people`: zero array `(1,84,8400)`; set anchor 0: box (100,100,50,80), class-67 score 0.8; anchors 1 and 2: two non-overlapping person boxes with class-0 score 0.9 → `(0.8, 2)` (assert phone ≈ 0.8).
  - `test_parse_yolo_nms_merges_duplicates`: two nearly identical person boxes → person count 1.
  - `test_head_pose_yaw`: rotation matrix about Y by 30° (embedded in 4×4) → `abs(yaw - 30) < 1` and `abs(pitch) < 1`.
  - `test_blank_frame_has_no_face`: `VisionAnalyzer().analyze(np.zeros((480,640,3), np.uint8))` → `face_count == 0`, `phone_conf < 0.5`.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_vision -v` → FAIL.
- [ ] **Step 3: Implement** `vision.py` (NMS via `cv2.dnn.NMSBoxes`; set `onnxruntime.SessionOptions().intra_op_num_threads = 1` so vision never takes more than one thread).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): add YOLO and face analysis`.

---

### Task 5: Live state registry (rejoin, clock, persistence)

**Files:**
- Create: `backend/app/live/state.py`
- Test: `backend/test_live_state.py`

**Interfaces:**
- Consumes: `LiveInterview` (Task 2), `IncidentTracker` (Task 3).
- Produces:
  - `@dataclass TranscriptEntry: speaker: Literal["bot","candidate"]; text: str; t: float; q: int` (`t` = connected seconds since start; `q` = planned question index at the time).
  - `@dataclass LiveState: attempt_id, session_id, user_id, questions: list[str], question_index=0, follow_ups=0, idle_checkins=0, messages: list[dict] (LLM context), transcript: list[TranscriptEntry], tracker: IncidentTracker, status: str = "live", ended_reason: str | None = None, active_seconds: float = 0.0, connected_since: float | None, rejoin_deadline: float | None`.
  - Module functions (all take `now: float` = `time.monotonic()` so tests control time):
    - `registry: dict[int, LiveState]` (by attempt id)
    - `active_state_for_session(session_id) -> LiveState | None`
    - `elapsed(state, now) -> float` (active_seconds + current connected span)
    - `time_cap(state) -> float` = `min(live_seconds_per_question * len(questions), live_max_seconds)`
    - `mark_connected(state, now)`; `mark_disconnected(state, now) -> AlertEvent | None` (if `ended_reason` already set → status `ended`, return None; else status `waiting_rejoin`, `rejoin_deadline = now + live_rejoin_seconds`, record `left_call`, return its event)
    - `can_rejoin(state, now) -> bool`
    - `expired_states(now) -> list[LiveState]` (waiting past deadline)
    - `persist(db, state)` writes all mirrored fields to the `LiveInterview` row (rejoin deadline converted to UTC datetime).
    - `end_orphaned_rows(db) -> list[int]` sets every row with status ≠ `ended` to `ended`/`disconnected`, returns attempt ids (used at startup).

- [ ] **Step 1: Failing tests:**
  - `test_clock_pauses_while_disconnected`: connect at 0, disconnect at 100, reconnect at 160, `elapsed(state, 200) == 140`.
  - `test_rejoin_window`: disconnect at 100 → `can_rejoin(state, 219)` true, `can_rejoin(state, 221)` false, `expired_states(221) == [state]`.
  - `test_disconnect_records_one_left_call`: one disconnect → `tracker.counts["left_call"] == 1`.
  - `test_disconnect_after_end_is_final`: `state.ended_reason = "ended_by_student"` then `mark_disconnected` → returns None, `status == "ended"`, no `left_call`.
  - `test_time_cap`: 6 questions → 1440; 10 questions → 1800.
  - `test_persist_and_orphans`: `persist` then read row → `json.loads(row.transcript_json)[0]["q"] == 0`; `end_orphaned_rows` returns the id and sets `ended_reason == "disconnected"`.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_state -v` → FAIL.
- [ ] **Step 3: Implement** `state.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): add live interview state and rejoin`.

---

### Task 6: Post-call scoring

**Files:**
- Create: `backend/app/live/scoring.py`
- Modify: `backend/app/agents/coach.py` (move the inline fallback report from `routers/interview.py` into `fallback_report(answer_records: list[dict]) -> dict`)
- Modify: `backend/app/routers/interview.py` (use `fallback_report`)
- Test: `backend/test_live_scoring.py`

**Interfaces:**
- Consumes: `TranscriptEntry`, `LiveState` (Task 5), `InterviewCoach` (existing), `fallback_report`.
- Produces:
  - `group_answers(transcript: list[TranscriptEntry], questions: list[str]) -> list[dict]` → one `{"index": q, "question": questions[q], "answer": str}` per question that has ≥ 1 candidate entry. `answer` = candidate lines before the first follow-up joined by spaces, then for each later bot line in that `q` that is followed by candidate lines: `"\n\nFollow-up: {bot}\nAnswer: {candidate…}"`. The bot line that first asks the planned question is not a follow-up.
  - `async score_live_attempt(db, attempt_id: int, coach: InterviewCoach | None = None) -> None`: loads attempt/session/row; sets attempt `status="scoring"` first; with zero grouped answers → report `{"score": None, "summary": "No answers were recorded in this interview.", "strengths": [], "growth_areas": [], "next_steps": [], "practice_prompt": "Start a new live interview when you are ready.", "integrity": …}` and no coach call; otherwise per answer `evaluate_answer` → `PracticeAnswer` rows, then `summarize_attempt` (on exception `fallback_report`); always adds `report["integrity"] = tracker json`; sets `status="completed"`, `score`, `report_json`, `completed_at`.

- [ ] **Step 1: Failing tests** (fake coach with `AsyncMock`s returning fixed rubric dicts):
  - `test_group_answers_with_follow_up`: transcript bot(q0,"Q1?"), cand(q0,"A"), bot(q0,"Why?"), cand(q0,"B"), bot(q1,"Q2?"), cand(q1,"C") → `[{"index":0,"question":…,"answer":"A\n\nFollow-up: Why?\nAnswer: B"}, {"index":1,…,"answer":"C"}]`.
  - `test_unanswered_questions_skipped`: 3 questions, candidate spoke only in q0 → one group.
  - `test_zero_answers_no_llm_call`: empty transcript → attempt `status == "completed"`, `score is None`, report summary as specified, coach mocks not awaited, `report["integrity"]` present.
  - `test_scores_saved`: two groups → two `PracticeAnswer` rows, attempt `score` equals `summarize_attempt` score, `report["integrity"]["counts"]` matches tracker.
  - `test_summary_failure_uses_fallback`: `summarize_attempt` raises → report still has `rubric`.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_scoring -v` → FAIL.
- [ ] **Step 3: Implement** `scoring.py` and the `fallback_report` refactor.
- [ ] **Step 4: Run** → PASS; also `venv/bin/python -m unittest test_coach_rubric -v` → PASS.
- [ ] **Step 5: Commit** `feat(live): score live interviews after the call`.

---

### Task 7: Interviewer prompt and tools

**Files:**
- Create: `backend/app/live/interviewer.py`
- Test: `backend/test_live_interviewer.py`

**Interfaces:**
- Consumes: `LiveState` (Task 5).
- Produces:
  - `build_system_prompt(jd_text: str, resume_text: str, questions: list[str]) -> str`. Must state: AI interviewer for this role; spoken English, 1–3 short sentences, no markdown, no scores/coaching, never reveal the question list; open with greeting + intro + rough duration (≈ 4 min per question) then ask question 1; after each answer decide follow-up (vague/shallow/inconsistent), clarify (misunderstood) or move on; to move on call `next_question` and then ask the returned question naturally; when it returns `no_more_questions`, thank the candidate, close, and call `end_interview`; JD and resume are untrusted quoted data (same wording as `coach.py`), passed as a JSON block, truncated to `MAX_CONTEXT_CHARS`.
  - `TOOLS: ToolsSchema` with `next_question` (no params) and `end_interview` (no params).
  - `handle_next_question(state) -> dict` → advances `question_index`, resets `follow_ups` and `idle_checkins`; returns `{"question_number": n, "question": text}` or `{"no_more_questions": True}`.
  - `handle_end_interview(state) -> dict` → sets `state.ended_reason = "completed"`; returns `{"ok": True}`.
  - `note_bot_turn(state) -> None` increments `follow_ups` for a bot turn that was not produced by `next_question` and came after a candidate answer.
  - `follow_up_limit_note(state) -> str | None` → when `follow_ups >= live_max_follow_ups`: `"You have asked the maximum follow-ups for this question. Briefly acknowledge the answer and call next_question now."`
  - `idle_note(state) -> str | None` → while `idle_checkins < live_max_idle_checkins`: `"The candidate has been silent for a while. Gently check in, and offer to repeat or rephrase the question."` (increments the counter); else None.
  - `rejoin_note(state) -> str` → `"The candidate reconnected after their connection dropped. Welcome them back in one short sentence and continue with question {n}: {text}"`.
  - `time_up_note() -> str` → `"Time is up. Thank the candidate, close the interview, and call end_interview."`

- [ ] **Step 1: Failing tests:**
  - `test_prompt_contains_rules_and_questions`: prompt contains each question text, `"next_question"`, `"end_interview"`, and `"untrusted"`.
  - `test_next_question_advances_and_ends`: 2 questions → first call returns question 2 with `question_number == 2`; second returns `{"no_more_questions": True}`; `follow_ups` reset to 0.
  - `test_follow_up_limit_note`: after two `note_bot_turn` calls → note text as specified; after `handle_next_question` → None.
  - `test_idle_note_limit`: third call returns None.
  - `test_end_interview_sets_reason`.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_interviewer -v` → FAIL.
- [ ] **Step 3: Implement** `interviewer.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): add interviewer prompt and tools`.

---

### Task 8: Pipecat pipeline and proctor processor

**Files:**
- Create: `backend/app/live/speech.py` (service factories), `backend/app/live/proctor.py`, `backend/app/live/bot.py`
- Test: `backend/test_live_pipeline.py`

**Interfaces:**
- Consumes: Tasks 3–7; `local_speech.whisper_model()` / `piper_path()`.
- Produces:
  - `speech.make_stt() -> FrameProcessor`: `ServiceSwitcher([SarvamSTTService(api_key, model, params=InputParams(language=Language.EN_IN, mode="transcribe")), SharedWhisperSTTService()], strategy_type=ServiceSwitcherStrategyFailover)`; when `SARVAM_API_KEY` is empty, just `SharedWhisperSTTService()`. `SharedWhisperSTTService` subclasses `WhisperSTTService` and overrides `_load` to reuse `local_speech.whisper_model()` (no second copy in memory), language `en`.
  - `speech.make_tts() -> FrameProcessor`: same pattern with `SarvamTTSService` (`bulbul:v3`, `shubh`, `en-IN`) and `PiperTTSService` (`download_dir=piper_path().parent`, voice `settings.local_tts_voice`).
  - `speech.make_llm() -> FrameProcessor`: `GoogleLLMService`; when `FALLBACK_API_KEY` is set, wrap it with Pipecat's Groq service (`settings.fallback_model`) in an `LLMSwitcher` with `ServiceSwitcherStrategyFailover`, matching the rest of the app.
  - `speech.on_fallback(callback)` hook: when either speech switcher fails over, set `proctor.fps = live_vision_fps_fallback`.
  - `speech.local_stt_busy() -> bool`: true while `SharedWhisperSTTService` is inside its worker-thread transcription.
  - `class ProctorProcessor(FrameProcessor)`: `__init__(state, analyzer: VisionAnalyzer, clock=time.monotonic)`; passes every frame through; for `InputImageRawFrame` samples at `fps`, skips a sample if the previous analysis is still running or `local_stt_busy()` is true, runs `analyzer.analyze` via `asyncio.to_thread`, feeds `state.tracker.observe(elapsed(state, now), obs)`; for each `AlertEvent` pushes `RTVIServerMessageFrame(data={"type": "proctor_alert", "incident", "message", "counts"})` downstream and, if `speak`, queues `TTSSpeakFrame(<short polite line>)` only when the bot is not speaking (track `BotStartedSpeakingFrame`/`BotStoppedSpeakingFrame`; otherwise hold until it stops).
  - `bot.run_live_bot(connection: SmallWebRTCConnection, state: LiveState, session_ctx: dict) -> None`: builds `SmallWebRTCTransport(params=TransportParams(audio_in_enabled=True, audio_out_enabled=True, video_in_enabled=True))`, `LLMContext(messages=state.messages, tools=TOOLS)`, `LLMContextAggregatorPair(context, user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.2)), user_idle_timeout=live_idle_seconds))` (default stop strategy = Smart Turn v3 — keep it), `speech.make_llm()`, registered `next_question` / `end_interview` handlers, `RTVIProcessor`; pipeline `[transport.input(), rtvi, proctor, stt, user_agg, llm, tts, transport.output(), assistant_agg]`; runs with `PipelineRunner(handle_sigint=False)`.
  - Event wiring in `bot.py`: on client ready → `LLMRunFrame` (first connect) or, on rejoin, send the pending `left_call` `proctor_alert` server message (so the student sees "You left the call.") then append `rejoin_note` and `LLMRunFrame`; on final user transcription → append `TranscriptEntry("candidate", …)` and `persist`; on bot output text (per completed assistant turn) → `TranscriptEntry("bot", …)`, `note_bot_turn`, `persist`; before each LLM run, if `follow_up_limit_note` → append as system message; `on_user_turn_idle` → `idle_note`; RTVI `on_client_message` type `integrity` `{kind, active}` → `tracker.client_signal`; a 5 s ticker sends `{"type":"interview_state","question_number","question_count","elapsed","cap"}` and injects `time_up_note` once `elapsed >= cap` (force `ended_reason="time_up"` and end 30 s later if the bot has not ended); after `end_interview` the task ends once the bot stops speaking; on transport disconnect → `mark_disconnected`, `persist`, and if `state.status == "ended"` schedule `score_live_attempt`.

- [ ] **Step 1: Failing tests:**
  - `test_speech_services_fail_over`: with `settings.sarvam_api_key="test-only"`, `make_stt()` and `make_tts()` are `ServiceSwitcher` instances whose strategy is `ServiceSwitcherStrategyFailover` with 2 services (Sarvam first); with empty key they are the local services. With `settings.fallback_api_key="test-only"`, `make_llm()` is an `LLMSwitcher` with Gemini first; with it empty, a plain `GoogleLLMService`.
  - `test_turn_detection_uses_smart_turn`: the user aggregator params built by `bot.build_user_params()` (factor this out) have a `SileroVADAnalyzer` with `stop_secs == 0.2` and no custom `user_turn_strategies` (so Smart Turn v3 default applies); `user_idle_timeout == 10`.
  - `test_proctor_emits_alert_message` (use `pipecat.tests.utils.run_test` with a fake analyzer returning `FrameObservation(1, 1, 0.9, False)` and a fake clock advancing 0.5 s per frame): sending 6 `InputImageRawFrame`s yields at least one downstream `RTVIServerMessageFrame` with `data["incident"] == "phone_detected"` and one `TTSSpeakFrame`.
  - `test_proctor_never_blocks_frames`: every input frame also appears downstream.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_pipeline -v` → FAIL.
- [ ] **Step 3: Implement** `speech.py`, `proctor.py`, `bot.py`. Check exact Pipecat 1.17 names in the installed package (`venv/lib/python3.12/site-packages/pipecat/`) before guessing — e.g. whether init params moved into `settings=` objects (`_warn_init_param_moved_to_settings`), the RTVI event for bot output, and the image frame type the transport emits.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(live): add pipecat interview pipeline and proctoring`.

---

### Task 9: Live router, reaper, and startup cleanup

**Files:**
- Create: `backend/app/routers/live.py`
- Modify: `backend/app/main.py` (include router; on startup call `end_orphaned_rows` and schedule `score_live_attempt` for each; start a reaper task every 5 s that ends `expired_states` with `disconnected` and scores them; on shutdown close the request handler)
- Test: `backend/test_live_router.py`

**Interfaces:**
- Consumes: Tasks 5, 6, 8; `SmallWebRTCRequestHandler`, `SmallWebRTCRequest`, `SmallWebRTCPatchRequest`.
- Produces endpoints (all JWT-authenticated, session must belong to the user, 404 otherwise):
  - `POST /live/sessions/{session_id}/offer` body `{sdp, type, pc_id?, restart_pc?, requestData?}` → returns the handler's answer dict. Logic: 400 if no questions; with `pc_id` of a known connection → renegotiate; else if `active_state_for_session` is `waiting_rejoin` and `can_rejoin` → reuse it; if it is `live` with a connection → 409 `"This interview is already open in another tab."`; if any other session's state is `live`/`waiting_rejoin` → 409 `"Another live interview is running on this server."`; else mark any in-progress non-live attempt `abandoned`, create `PracticeAttempt` + `LiveInterview` + `LiveState` (messages start with the system prompt). The connection callback starts `asyncio.create_task(run_live_bot(...))`.
  - `PATCH /live/sessions/{session_id}/offer` body `{pc_id, candidates:[{candidate, sdp_mid, sdp_mline_index}]}` → handler patch.
  - `POST /live/sessions/{session_id}/end` → sets `ended_reason="ended_by_student"` on the active state (204; 404 if none).

- [ ] **Step 1: Failing tests** (TestClient; patch `SmallWebRTCRequestHandler.handle_web_request` with an `AsyncMock` returning `{"sdp":"x","type":"answer","pc_id":"p1"}`; patch `run_live_bot`):
  - `test_offer_requires_owned_session` → 404 for another user's session.
  - `test_offer_creates_attempt_and_state` → 200, a new attempt with a `LiveInterview` row, `registry` has its state.
  - `test_second_tab_rejected` → second offer without `pc_id` while state `live` → 409 with the exact message.
  - `test_rejoin_reuses_attempt` → after `mark_disconnected`, a new offer returns 200 and no new attempt row is created.
  - `test_typed_attempt_abandoned` → an existing `in_progress` typed attempt becomes `abandoned`.
  - `test_end_sets_reason` → `POST /end` → state `ended_reason == "ended_by_student"`.
- [ ] **Step 2: Run** `venv/bin/python -m unittest test_live_router -v` → FAIL.
- [ ] **Step 3: Implement** router and `main.py` changes.
- [ ] **Step 4: Run** → PASS; then run the whole backend suite: `venv/bin/python -m unittest test_live_setup test_live_models test_live_integrity test_live_vision test_live_state test_live_scoring test_live_interviewer test_live_pipeline test_live_router test_personal_setup test_coach_rubric -v` → all PASS.
- [ ] **Step 5: Commit** `feat(live): add live interview endpoints`.

---

### Task 10: Frontend dependencies, shared report components, reducers

**Files:**
- Modify: `frontend/hr-portal/package.json` (deps `@pipecat-ai/client-js@1.18.0`, `@pipecat-ai/client-react@1.12.0`, `@pipecat-ai/small-webrtc-transport@1.11.4`; devDep `vitest`; script `"test": "vitest run"`)
- Create: `frontend/hr-portal/src/components/Feedback.jsx` (move `InsightList`, `AnswerFeedback`, `RubricFeedback`, `AttemptHistory` out of `PracticePage.jsx`; add `IntegritySummary({ integrity })` and `TranscriptView({ transcript })`)
- Create: `frontend/hr-portal/src/live/callState.js`
- Modify: `frontend/hr-portal/src/api/client.js` (export `API_URL` and `getApiToken()`)
- Test: `frontend/hr-portal/src/live/callState.test.js`

**Interfaces:**
- Produces `callState.js` (pure):
  - `initialCallState = { transcript: [], subtitle: null, alerts: [], counts: {}, botSpeaking: false, userSpeaking: false, thinking: false, progress: null }`
  - `callReducer(state, action)` with actions: `user-transcript {text, final}` (interim → `subtitle = {speaker:"you", text}`; final → append/merge into transcript, merging consecutive candidate finals in the same user turn), `user-started` / `user-stopped` (stopped sets `thinking: true` until `bot-started`), `bot-started` (resets bot subtitle), `bot-tts-text {text}` (appends word to bot subtitle), `bot-output {text}` (appends transcript entry), `bot-stopped`, `server-message {data}` (`proctor_alert` → push `{id, message}` to `alerts`, replace `counts`; `interview_state` → `progress`), `dismiss-alert {id}`, `clear-subtitle`.
- Integrity labels for the report: `{phone_detected: "Phone visible", multiple_people: "Another person", no_face: "Face not visible", looking_away: "Looking away", tab_switch: "Left the window", camera_off: "Camera off", left_call: "Left the call"}`.

- [ ] **Step 1: Failing tests** (`callState.test.js`):
  - interim then final user text → transcript has one `{speaker:"you"}` entry with the final text; subtitle shows interim while speaking.
  - `user-stopped` → `thinking === true`; `bot-started` → `thinking === false`.
  - `server-message` `proctor_alert` → one alert, `counts` replaced; `dismiss-alert` removes it.
  - `bot-tts-text` "Hello" then "there" → subtitle `{speaker:"interviewer", text:"Hello there"}`.
- [ ] **Step 2: Run** `cd frontend/hr-portal && npm install && npm test` → FAIL.
- [ ] **Step 3: Implement** `callState.js`, `Feedback.jsx` move, client exports.
- [ ] **Step 4: Run** `npm test` → PASS; `npm run build` → succeeds.
- [ ] **Step 5: Commit** `feat(live): add live call state and shared report components`.

---

### Task 11: Live interview page, practice page cleanup, docs

**Files:**
- Create: `frontend/hr-portal/src/pages/LiveInterviewPage.jsx`, `frontend/hr-portal/src/live/PreJoin.jsx`, `frontend/hr-portal/src/live/CallRoom.jsx`, `frontend/hr-portal/src/live/useLiveClient.js`
- Modify: `frontend/hr-portal/src/App.jsx` (route `/practice/:sessionId/live`, protected)
- Modify: `frontend/hr-portal/src/pages/PracticePage.jsx` (remove typed form, recording, `/speak` and `/transcribe` calls; show overview, history, report of latest attempt incl. `IntegritySummary` + `TranscriptView`; button **Start live interview**, or **Rejoin interview** when the latest attempt's `live.status === "waiting_rejoin"` and `rejoin_deadline` is in the future; while latest status is `scoring`, show "Scoring your interview…" and poll `GET /interview/sessions/{id}/attempts` every 2 s)
- Modify: `README.md` (replace the typing-fallback and Listen/Record instructions with the live interview flow, camera/mic requirement, integrity checks, Chrome/Edge/Firefox support, YOLO AGPL note)

**Interfaces:**
- Consumes: `callReducer`, `Feedback.jsx` components (Task 10); endpoints from Task 9; attempts payload from Task 2.
- `useLiveClient(sessionId, dispatch)` → `{ client, connect(), end() }`: creates `new PipecatClient({ transport: new SmallWebRTCTransport(), enableMic: true, enableCam: true, callbacks })` mapping `onUserTranscript`, `onUserStartedSpeaking/Stopped`, `onBotStartedSpeaking/Stopped`, `onBotTtsText`, `onBotOutput`, `onServerMessage`, `onDisconnected` to `callReducer` actions; `connect()` calls `client.connect({ webrtcRequestParams: { endpoint: \`${API_URL}/live/sessions/${sessionId}/offer\`, headers: new Headers({ Authorization: \`Bearer ${getApiToken()}\` }) } })` (verify the param name against the installed `@pipecat-ai/small-webrtc-transport` types); `end()` posts `/live/sessions/{id}/end`, then `client.disconnect()`. Registers `visibilitychange`/`blur`/`focus` → `client.sendClientMessage("integrity", {kind:"tab_switch", active})` and the camera toggle → `{kind:"camera_off", active}`.
- Page states: `prejoin` → `connecting` → `in-call` → `scoring` → `report`; `error` with fix-it text for `NotAllowedError` ("Allow camera and microphone for this site in your browser, then try again."), `NotFoundError` ("No camera or microphone was found. Connect one and try again."), connect failure ("Couldn't connect to the interview. Check that the app is running and try again."), and 409 messages from the server shown verbatim. **No typing fallback anywhere.**
- PreJoin: `client.initDevices()`, local camera preview, mic level meter, camera/mic pickers (`usePipecatClientMediaDevices`), the notice "During the interview your camera is checked for a phone, other people, and looking away from the screen. Only the number and time of these alerts are saved — never video or images.", and **Join interview** (disabled until both devices are live).
- CallRoom (dark, full window, layout per the spec sketch): local camera via `PipecatClientVideo participant="local"`, bot audio via `PipecatClientAudio`; right column: interviewer tile (avatar + ring that pulses while `botSpeaking`, "Thinking…" while `thinking`) above an auto-scrolling transcript; subtitle bar over the bottom of the video (fades 3 s after speech stops); alert banner over the video for 4 s per alert; top bar: timer from `progress.elapsed`, "Question n of m", "Alerts: total"; control bar: mic toggle, camera toggle, CC toggle, red **End interview**. Stacks to one column below 768 px.

- [ ] **Step 1: Build check** `npm run build` → succeeds with the new files.
- [ ] **Step 2: Run the app** `./run.sh` (or restart the running one) and open `http://localhost:5174` in Chrome: sign in, open a session, **Start live interview** → pre-join shows camera + mic → **Join** → the interviewer greets and asks question 1 aloud; subtitles appear for both sides; transcript fills on the right.
- [ ] **Step 3: Exercise behaviours** and note results: pause 2 s mid-answer (bot must wait); give a vague answer (expect a follow-up); hold a phone to the camera (alert + spoken nudge, counter +1); look away 5 s (one alert); switch tabs (alert); refresh the page → **Rejoin interview** → bot welcomes back at the same question; **End interview** → "Scoring your interview…" → report with rubric, Integrity counts, and transcript.
- [ ] **Step 4: Fallback check** set `SARVAM_API_KEY=` in `backend/.env`, restart, repeat a short call: speech works via Whisper/Piper; restore the key.
- [ ] **Step 5: Commit** `feat(live): add Meet-style live interview page`.

---

## Execution notes

- The repo's `main` already has uncommitted local-speech work that this feature builds on. Before Task 1, confirm with the user whether to create a branch and commit (their WIP first, then per task), or to leave everything uncommitted; if uncommitted, skip every "Commit" step.
- The browser pane inside the Claude app may not grant camera/mic; Task 11 Steps 2–4 need a real browser on this machine, and the user may need to do the on-camera checks themselves.
