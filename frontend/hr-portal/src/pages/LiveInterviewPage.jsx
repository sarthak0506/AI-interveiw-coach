import { PipecatClientAudio, PipecatClientProvider } from "@pipecat-ai/client-react";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { fetchJson } from "../api/client";
import CallRoom from "../live/CallRoom";
import { callReducer, initialCallState, isRejoinable } from "../live/callState";
import PreJoin from "../live/PreJoin";
import { useLiveClient } from "../live/useLiveClient";

const CONNECT_ERROR = "Couldn't connect to the interview. Check that the app is running and try again.";

async function connectErrorMessage(error) {
  const response = error instanceof Response ? error : error?.response instanceof Response ? error.response : null;
  if (response) {
    const data = await response.clone().json().catch(() => null);
    if (data?.detail) return data.detail;
    if (response.status === 401) return "Your sign-in has expired. Sign in again, then rejoin.";
  }
  if (typeof error?.message === "string" && error.message.includes("Interview setup took longer")) return error.message;
  if (error?.status === 409 && /previous connection is still closing/i.test(error?.message || "")) return error.message;
  if (error?.status === 409) return "This interview is already open. Close the other interview tab, then try again.";
  if (error?.status === 401) return "Your sign-in has expired. Sign in again, then rejoin.";
  if (typeof error?.message === "string" && /already open|Another live interview|previous connection is still closing/i.test(error.message)) return error.message;
  return CONNECT_ERROR;
}

export default function LiveInterviewPage() {
  const { sessionId } = useParams();
  const navigate = useNavigate();
  const [call, dispatch] = useReducer(callReducer, initialCallState);
  const [phase, setPhase] = useState("prejoin");
  const [joinError, setJoinError] = useState("");
  const [rejoin, setRejoin] = useState(false);
  const [ending, setEnding] = useState(false);
  const phaseRef = useRef(phase);
  const endedRef = useRef(false);
  phaseRef.current = phase;
  endedRef.current = endedRef.current || Boolean(call.ended);

  const handleDisconnected = useCallback(() => {
    if (endedRef.current) {
      setPhase("scoring");
    } else if (phaseRef.current === "in-call") {
      setRejoin(true);
      setPhase("dropped");
    }
  }, []);

  const { client, connect, end, reset, reportIntegrity } = useLiveClient(sessionId, dispatch, handleDisconnected);

  useEffect(() => {
    fetchJson(`/interview/sessions/${sessionId}/attempts`).then((attempts) => {
      const latest = attempts[0];
      if (latest?.status === "scoring") navigate(`/practice/${sessionId}`, { replace: true });
      else if (isRejoinable(latest)) setRejoin(true);
    }).catch(() => {});
  }, [navigate, sessionId]);

  useEffect(() => {
    if (phase === "dropped") {
      reset();
      setPhase("prejoin");
    }
  }, [phase, reset]);

  useEffect(() => {
    if (!call.ended || phase !== "in-call") return undefined;
    // The interviewer closed the call; make sure we leave even if the server's hang-up is slow.
    const timer = setTimeout(() => client.disconnect().catch(() => {}), 8000);
    return () => clearTimeout(timer);
  }, [call.ended, client, phase]);

  useEffect(() => {
    if (phase !== "scoring") return undefined;
    let active = true;
    const startedAt = Date.now();
    const poll = async () => {
      const attempts = await fetchJson(`/interview/sessions/${sessionId}/attempts`).catch(() => null);
      if (!active) return;
      const done = attempts?.[0]?.status === "completed";
      if (done || Date.now() - startedAt > 180000) navigate(`/practice/${sessionId}`, { replace: true });
      else setTimeout(poll, 2000);
    };
    poll();
    return () => {
      active = false;
    };
  }, [navigate, phase, sessionId]);

  const join = async () => {
    setJoinError("");
    setPhase("connecting");
    try {
      await connect();
      setPhase("in-call");
    } catch (error) {
      setJoinError(await connectErrorMessage(error));
      setPhase("prejoin");
      reset();
    }
  };

  const endInterview = async () => {
    setEnding(true);
    endedRef.current = true;
    try {
      await end();
    } catch {
      // Ending is best-effort; the server also ends the call when the connection closes.
    }
    setPhase("scoring");
  };

  return (
    <PipecatClientProvider client={client}>
      {phase === "prejoin" && <PreJoin sessionId={sessionId} onJoin={join} joinError={joinError} rejoin={rejoin} />}
      {(phase === "connecting" || phase === "in-call") && (
        <CallRoom sessionId={sessionId} call={call} dispatch={dispatch} connecting={phase === "connecting"} onEnd={endInterview}
          ending={ending} reportIntegrity={reportIntegrity} />
      )}
      {phase === "scoring" && (
        <main className="flex min-h-screen items-center justify-center bg-[#202124] px-4 text-center text-slate-100">
          <div>
            <div className="mx-auto h-10 w-10 animate-spin rounded-full border-4 border-slate-600 border-t-[#8ab4f8]" aria-hidden="true" />
            <h1 className="mt-5 text-xl font-semibold">Scoring your interview…</h1>
            <p className="mt-2 text-sm text-slate-300">This usually takes under a minute. Your report will open automatically.</p>
          </div>
        </main>
      )}
      <PipecatClientAudio />
    </PipecatClientProvider>
  );
}
