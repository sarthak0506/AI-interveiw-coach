// Pure state for the live call screen: transcript, subtitles, alerts, progress.

export const initialCallState = {
  transcript: [],
  partialUserText: "",
  subtitle: null,
  alerts: [],
  counts: {},
  botSpeaking: false,
  userSpeaking: false,
  thinking: false,
  progress: null,
  ended: null,
  mediaWarning: null,
};

export const INTEGRITY_LABELS = {
  phone_detected: "Phone visible",
  multiple_people: "Another person",
  no_face: "Face not visible",
  looking_away: "Looking away",
  tab_switch: "Left the window",
  camera_off: "Camera off",
  left_call: "Left the call",
};

export const INTEGRITY_NOTICE =
  "During the interview your camera is checked for a phone, other people, and looking away from the screen. "
  + "Only the number and time of these alerts are saved — never video or images.";

export function isRejoinable(attempt, now = new Date()) {
  const deadline = attempt?.live?.rejoin_deadline;
  return attempt?.live?.status === "waiting_rejoin" && Boolean(deadline) && new Date(deadline) > now;
}

export function formatClock(seconds) {
  const safe = Math.max(0, Math.floor(seconds || 0));
  return `${String(Math.floor(safe / 60)).padStart(2, "0")}:${String(safe % 60).padStart(2, "0")}`;
}

export function describeIncidents(integrity) {
  return (integrity?.incidents || []).map((incident) => ({
    label: INTEGRITY_LABELS[incident.type] || incident.type,
    at: formatClock(incident.start),
    duration: incident.duration == null ? null : `${Math.round(incident.duration)}s`,
  }));
}

let nextAlertId = 1;

function appendLine(transcript, speaker, text) {
  const clean = (text || "").trim();
  if (!clean) return transcript;
  const last = transcript[transcript.length - 1];
  if (last && last.speaker === speaker) {
    return [...transcript.slice(0, -1), { speaker, text: `${last.text} ${clean}` }];
  }
  return [...transcript, { speaker, text: clean }];
}

function serverMessage(state, data) {
  if (!data) return state;
  if (data.type === "proctor_alert") {
    return {
      ...state,
      alerts: [...state.alerts, { id: nextAlertId++, incident: data.incident, message: data.message }],
      counts: data.counts || state.counts,
    };
  }
  if (data.type === "interview_state") {
    return {
      ...state,
      counts: data.counts || state.counts,
      progress: {
        questionNumber: data.question_number,
        questionCount: data.question_count,
        elapsed: data.elapsed,
        cap: data.cap,
      },
    };
  }
  if (data.type === "media_status") {
    return { ...state, mediaWarning: data.warning || null };
  }
  if (data.type === "interview_ended") return { ...state, ended: data.reason || "completed" };
  return state;
}

export function callReducer(state, action) {
  switch (action.type) {
    case "user-started":
      return { ...state, userSpeaking: true, thinking: false };
    case "user-stopped":
      return { ...state, userSpeaking: false, thinking: true };
    case "user-transcript":
      if (!action.final) return {
        ...state,
        partialUserText: action.text || "",
        subtitle: { speaker: "you", text: action.text },
      };
      return {
        ...state,
        partialUserText: "",
        subtitle: { speaker: "you", text: action.text },
        transcript: appendLine(state.transcript, "you", action.text),
      };
    case "bot-started":
      return { ...state, botSpeaking: true, thinking: false, subtitle: { speaker: "interviewer", text: "" } };
    case "bot-tts-text": {
      const current = state.subtitle?.speaker === "interviewer" ? state.subtitle.text : "";
      const text = [current, (action.text || "").trim()].filter(Boolean).join(" ");
      return { ...state, subtitle: { speaker: "interviewer", text } };
    }
    case "bot-output":
      // Each sentence arrives twice (about to be spoken, then spoken) plus word-level
      // progress; keep only spoken sentences so the transcript shows what was said.
      if (action.outputType === "word" || action.spoken === false) return state;
      return { ...state, transcript: appendLine(state.transcript, "interviewer", action.text) };
    case "bot-stopped":
      return { ...state, botSpeaking: false };
    case "server-message":
      return serverMessage(state, action.data);
    case "dismiss-alert":
      return { ...state, alerts: state.alerts.filter((alert) => alert.id !== action.id) };
    case "integrity-counts":
      return { ...state, counts: action.counts || state.counts };
    case "clear-subtitle":
      return { ...state, subtitle: null };
    default:
      return state;
  }
}
