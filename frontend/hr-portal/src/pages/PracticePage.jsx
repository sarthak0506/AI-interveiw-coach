import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { fetchJson } from "../api/client";
import AppShell from "../components/AppShell";
import MatchOverview from "../components/MatchOverview";
import { AttemptHistory, RoundReport } from "../components/Feedback";
import { INTEGRITY_NOTICE, isRejoinable } from "../live/callState";

export default function PracticePage() {
  const { sessionId } = useParams();
  const [session, setSession] = useState(null);
  const [attempts, setAttempts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([
      fetchJson(`/interview/sessions/${sessionId}`),
      fetchJson(`/interview/sessions/${sessionId}/attempts`),
    ])
      .then(([sessionData, attemptData]) => {
        if (!active) return;
        setSession(sessionData);
        setAttempts(attemptData);
      })
      .catch((requestError) => {
        if (active) setError(requestError.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sessionId]);

  const latest = attempts[0];
  const scoring = latest?.status === "scoring" || (latest?.live?.status === "ended" && latest?.status === "in_progress");

  useEffect(() => {
    if (!scoring) return undefined;
    const timer = setTimeout(() => {
      fetchJson(`/interview/sessions/${sessionId}/attempts`).then(setAttempts).catch(() => {});
    }, 2000);
    return () => clearTimeout(timer);
  }, [attempts, scoring, sessionId]);

  if (loading) {
    return <AppShell><p className="py-16 text-center text-sm text-slate-600">Loading your practice…</p></AppShell>;
  }

  if (!session) {
    return (
      <AppShell>
        <section className="py-16 text-center">
          <h1 className="text-xl font-bold text-slate-900">Practice session unavailable</h1>
          <p role="alert" className="mt-3 text-sm text-red-700">{error || "This practice session could not be found."}</p>
          <Link to="/dashboard" className="btn-secondary mt-5">Back to my practice</Link>
        </section>
      </AppShell>
    );
  }

  const completed = attempts.filter((item) => item.status === "completed" && item.report);
  const latestReport = completed[0];
  const previousScore = completed.slice(1).find((item) => item.score != null)?.score;
  const scoreChange = latestReport?.score != null && previousScore != null ? latestReport.score - previousScore : null;
  const rejoinable = isRejoinable(latest);
  const hasQuestions = session.questions.length > 0;

  return (
    <AppShell>
      <div className="mb-6">
        <Link to="/dashboard" className="text-sm font-medium text-brand-700 hover:underline">← My practice</Link>
        <h1 className="mt-3 text-2xl font-bold text-slate-900">Interview practice</h1>
        <p className="mt-1 text-base font-medium text-slate-700">{roleTitle(session.jd_text)}</p>
        <details className="mt-2 max-w-3xl text-sm text-slate-600">
          <summary className="cursor-pointer font-medium text-brand-700 hover:underline">View job description</summary>
          <p className="mt-2 whitespace-pre-wrap leading-6">{session.jd_text}</p>
        </details>
      </div>

      {(session.match_score != null || session.match_report) && (
        <div className="mb-8">
          <MatchOverview score={session.match_score} report={session.match_report} />
        </div>
      )}

      {error && <p role="alert" className="mb-5 text-sm font-medium text-red-700">{error}</p>}

      <section className="border-b border-slate-200 pb-6">
        <h2 className="text-lg font-semibold text-slate-900">{rejoinable ? "Your interview was interrupted" : "Live interview"}</h2>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
          {rejoinable
            ? "Your connection dropped. Rejoin within 2 minutes and the interviewer will continue where you left off."
            : `A one-on-one video interview with an AI interviewer: ${session.questions.length} ${session.questions.length === 1 ? "question" : "questions"} tailored to the role and your resume, with follow-up questions based on your answers.`}
        </p>
        {!rejoinable && <p className="mt-2 max-w-2xl text-xs leading-5 text-slate-500">{INTEGRITY_NOTICE}</p>}
        {scoring
          ? <p className="mt-5 text-sm font-semibold text-brand-700" aria-live="polite">Scoring your interview…</p>
          : <Link to={`/practice/${sessionId}/live`} aria-disabled={!hasQuestions}
            className={`btn-primary mt-5 ${hasQuestions ? "" : "pointer-events-none opacity-60"}`}>
            {rejoinable ? "Rejoin interview" : completed.length ? "Start another interview" : "Start live interview"}
          </Link>}
        {!hasQuestions && <p className="mt-3 text-sm text-amber-700">This session has no questions yet.</p>}
      </section>

      {latestReport && <div className="mt-8"><RoundReport attempt={latestReport} scoreChange={scoreChange} /></div>}
      <AttemptHistory attempts={completed.slice(1)} />
    </AppShell>
  );
}

function roleTitle(jdText) {
  const firstLine = (jdText || "").split("\n").map((line) => line.trim()).find(Boolean) || "Practice interview";
  return firstLine.length > 90 ? `${firstLine.slice(0, 87)}…` : firstLine;
}
