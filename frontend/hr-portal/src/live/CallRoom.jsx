import {
  PipecatClientVideo,
  usePipecatClientCamControl,
  usePipecatClientMicControl,
} from "@pipecat-ai/client-react";
import { useEffect, useRef, useState } from "react";

import { fetchJson } from "../api/client";
import { formatClock as formatTime } from "./callState";


function useCallClock(progress) {
  const [extra, setExtra] = useState(0);
  useEffect(() => {
    setExtra(0);
    const timer = setInterval(() => setExtra((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [progress?.elapsed]);
  return (progress?.elapsed || 0) + extra;
}

export default function CallRoom({ sessionId, call, dispatch, connecting, onEnd, ending, reportIntegrity }) {
  const { enableMic, isMicEnabled } = usePipecatClientMicControl();
  const { enableCam, isCamEnabled } = usePipecatClientCamControl();
  const [captions, setCaptions] = useState(true);
  const transcriptEnd = useRef(null);
  const lastTranscriptText = call.transcript.at(-1)?.text;
  const seconds = useCallClock(call.progress);
  const alertTotal = Object.values(call.counts).reduce((sum, value) => sum + value, 0);
  const alert = call.alerts[0];

  useEffect(() => {
    if (!alert) return undefined;
    const timer = setTimeout(() => dispatch({ type: "dismiss-alert", id: alert.id }), 4000);
    return () => clearTimeout(timer);
  }, [alert, dispatch]);

  useEffect(() => {
    if (!call.subtitle || call.userSpeaking || call.botSpeaking) return undefined;
    const timer = setTimeout(() => dispatch({ type: "clear-subtitle" }), 3000);
    return () => clearTimeout(timer);
  }, [call.subtitle, call.userSpeaking, call.botSpeaking, dispatch]);

  useEffect(() => {
    transcriptEnd.current?.scrollIntoView({ block: "end" });
  }, [call.transcript.length, lastTranscriptText, call.partialUserText]);

  useEffect(() => {
    if (connecting) return undefined;
    const onVisibility = () => reportIntegrity("tab_switch", document.hidden);
    const onBlur = () => reportIntegrity("tab_switch", true);
    const onFocus = () => reportIntegrity("tab_switch", false);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("focus", onFocus);
    };
  }, [connecting, reportIntegrity]);

  useEffect(() => {
    if (connecting) return undefined;
    let active = true;
    const check = async () => {
      const result = await fetchJson(`/live/sessions/${sessionId}/media-status`).catch(() => null);
      if (!active || !result) return;
      dispatch({
        type: "server-message",
        data: {
          type: "media_status",
          warning: result.status === "waiting_rejoin"
            ? "The interview connection was lost. Rejoin to continue."
            : result.status === "live" && !result.received
              ? "Camera feed is not reaching the interview server; integrity monitoring is paused."
              : null,
        },
      });
    };
    check();
    const timer = window.setInterval(check, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [connecting, dispatch, sessionId]);

  const toggleCamera = () => {
    const next = !isCamEnabled;
    enableCam(next);
    reportIntegrity("camera_off", !next);
  };

  return (
    <main className="flex h-screen flex-col bg-[#202124] text-slate-100">
      <header className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
        <div className="flex items-center gap-3">
          <span className="flex items-center gap-2 font-medium tabular-nums">
            <span className={`h-2.5 w-2.5 rounded-full ${connecting ? "bg-amber-400" : "bg-red-500"}`} aria-hidden="true" />
            {connecting ? "Connecting…" : formatTime(seconds)}
          </span>
          {call.progress && <span className="text-slate-300">Question {call.progress.questionNumber} of {call.progress.questionCount}</span>}
        </div>
        <span className={`rounded-full px-3 py-1 text-xs font-semibold ${alertTotal ? "bg-amber-500/20 text-amber-200" : "bg-white/10 text-slate-300"}`}>
          Alerts: {alertTotal}
        </span>
      </header>

      <div className="grid min-h-0 flex-1 gap-3 px-3 pb-3 md:grid-cols-[minmax(0,1fr)_340px]">
        <section className="relative min-h-[240px] overflow-hidden rounded-2xl bg-black" aria-label="Your camera">
          <PipecatClientVideo participant="local" fit="cover" mirror className="h-full w-full" />
          {!isCamEnabled && <div className="absolute inset-0 flex items-center justify-center bg-[#3c4043] text-sm text-slate-200">Your camera is off</div>}
          <span className="absolute left-3 top-3 rounded bg-black/50 px-2 py-1 text-xs">You</span>
          {call.mediaWarning && <div role="status" className="absolute left-1/2 top-4 w-[min(92%,520px)] -translate-x-1/2 rounded-xl bg-amber-500/95 px-4 py-3 text-center text-sm font-semibold text-black shadow-lg">
            {call.mediaWarning}
          </div>}
          {alert && <div role="alert" className="absolute left-1/2 top-4 w-[min(92%,520px)] -translate-x-1/2 rounded-xl bg-red-600/95 px-4 py-3 text-center text-sm font-semibold shadow-lg">
            ⚠ {alert.message}
          </div>}
          {captions && call.subtitle?.text && <div aria-live="polite" className="absolute bottom-4 left-1/2 w-[min(92%,760px)] -translate-x-1/2 rounded-lg bg-black/75 px-4 py-2 text-center text-base leading-7">
            <span className="font-semibold text-[#8ab4f8]">{call.subtitle.speaker === "you" ? "You" : "Interviewer"}: </span>
            {call.subtitle.text}
          </div>}
        </section>

        <aside className="flex min-h-0 flex-col gap-3">
          <InterviewerTile speaking={call.botSpeaking} thinking={call.thinking} />
          <section className="flex min-h-[160px] flex-1 flex-col overflow-hidden rounded-2xl bg-[#2d2e31]" aria-label="Transcript">
            <h2 className="border-b border-white/10 px-4 py-3 text-sm font-semibold">Transcript</h2>
            <ol className="flex-1 space-y-3 overflow-y-auto px-4 py-3 text-sm leading-6">
              {call.transcript.length === 0 && <li className="text-slate-400">The conversation will appear here.</li>}
              {call.transcript.map((line, index) => <li key={index}>
                <p className={`text-xs font-semibold ${line.speaker === "you" ? "text-emerald-300" : "text-[#8ab4f8]"}`}>{line.speaker === "you" ? "You" : "Interviewer"}</p>
                <p className="text-slate-100">{line.text}</p>
              </li>)}
              {call.partialUserText && <li key="live-user-transcript" aria-live="polite">
                <p className="text-xs font-semibold text-emerald-300">You · live</p>
                <p className="text-slate-100">{call.partialUserText}</p>
              </li>}
              <li ref={transcriptEnd} aria-hidden="true" />
            </ol>
          </section>
        </aside>
      </div>

      <footer className="flex items-center justify-center gap-3 pb-5">
        <RoundButton label={isMicEnabled ? "Mute microphone" : "Unmute microphone"} active={isMicEnabled} onClick={() => enableMic(!isMicEnabled)}>
          {isMicEnabled ? <MicIcon /> : <MicOffIcon />}
        </RoundButton>
        <RoundButton label={isCamEnabled ? "Turn camera off" : "Turn camera on"} active={isCamEnabled} onClick={toggleCamera}>
          {isCamEnabled ? <CamIcon /> : <CamOffIcon />}
        </RoundButton>
        <RoundButton label={captions ? "Hide captions" : "Show captions"} active={captions} onClick={() => setCaptions((value) => !value)}>
          <span className="text-xs font-bold">CC</span>
        </RoundButton>
        <button type="button" onClick={onEnd} disabled={ending || connecting}
          className="h-12 rounded-full bg-red-600 px-6 text-sm font-semibold text-white transition hover:bg-red-500 disabled:opacity-60">
          {ending ? "Ending…" : "End interview"}
        </button>
      </footer>
    </main>
  );
}

function InterviewerTile({ speaking, thinking }) {
  return (
    <section className="flex aspect-video flex-col items-center justify-center rounded-2xl bg-[#3c4043]" aria-label="AI interviewer">
      <div className={`flex h-20 w-20 items-center justify-center rounded-full bg-brand-600 text-2xl font-bold text-white transition ${speaking ? "ring-4 ring-[#8ab4f8] ring-offset-4 ring-offset-[#3c4043] animate-pulse" : ""}`}>AI</div>
      <p className="mt-3 text-sm font-medium">AI Interviewer</p>
      <p className="h-5 text-xs text-slate-300" aria-live="polite">{speaking ? "Speaking…" : thinking ? "Thinking…" : ""}</p>
    </section>
  );
}

function RoundButton({ label, active, onClick, children }) {
  return (
    <button type="button" onClick={onClick} aria-label={label} title={label}
      className={`flex h-12 w-12 items-center justify-center rounded-full transition ${active ? "bg-[#3c4043] text-white hover:bg-[#4a4e51]" : "bg-red-600 text-white hover:bg-red-500"}`}>
      {children}
    </button>
  );
}

const iconProps = { width: 22, height: 22, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true };
const MicIcon = () => <svg {...iconProps}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg>;
const MicOffIcon = () => <svg {...iconProps}><path d="M3 3l18 18M9 9v2a3 3 0 0 0 5 2.2M15 9.3V6a3 3 0 0 0-5.7-1.3M5 11a7 7 0 0 0 11.5 5.4M19 11a7 7 0 0 1-.6 2.8M12 18v3" /></svg>;
const CamIcon = () => <svg {...iconProps}><rect x="3" y="6" width="13" height="12" rx="2" /><path d="M16 10l5-3v10l-5-3z" /></svg>;
const CamOffIcon = () => <svg {...iconProps}><path d="M3 3l18 18M16 16v0a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h1M10 6h4a2 2 0 0 1 2 2v2l5-3v10" /></svg>;
