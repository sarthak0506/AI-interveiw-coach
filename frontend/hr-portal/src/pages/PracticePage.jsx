import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { fetchJson } from "../api/client";
import AppShell from "../components/AppShell";
import {
  AnswerFeedback,
  AttemptHistory,
  InsightList,
  IntegritySummary,
  RubricFeedback,
  TranscriptView,
} from "../components/Feedback";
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
      <div className="mb-7 flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to="/dashboard" className="text-sm font-medium text-brand-700 hover:underline">← My practice</Link>
          <h1 className="mt-3 text-2xl font-bold text-slate-900">Interview practice</h1>
          <p className="mt-2 max-w-3xl whitespace-pre-wrap text-sm leading-6 text-slate-600">{session.jd_text}</p>
        </div>
        {session.match_score != null && (
          <div className="border-l-2 border-brand-600 pl-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Resume match</p>
            <p className="mt-1 text-2xl font-bold tabular-nums text-slate-900">{session.match_score}<span className="text-sm font-medium text-slate-500"> / 100</span></p>
          </div>
        )}
      </div>

      {session.match_report && <div className="mb-7 grid gap-5 border-y border-slate-200 py-5 sm:grid-cols-3">
        <InsightList title="Relevant strengths" items={session.match_report.strengths} />
        <InsightList title="Skills to build" items={session.match_report.gaps} />
        <InsightList title="Study plan" items={session.match_report.study_plan} />
      </div>}

      {error && <p role="alert" className="mb-5 text-sm font-medium text-red-700">{error}</p>}

      <section className="border-b border-slate-200 pb-6">
        <h2 className="text-lg font-semibold text-slate-900">{rejoinable ? "Your interview was interrupted" : "Live interview"}</h2>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
          {rejoinable
            ? "Your connection dropped. Rejoin within 2 minutes and the interviewer will continue where you left off."
            : `A one-on-one video interview with an AI interviewer: ${session.questions.length} questions tailored to the role and your resume, with follow-up questions based on your answers.`}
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

      {latestReport && <LatestReport attempt={latestReport} scoreChange={scoreChange} />}
      <AttemptHistory attempts={completed.slice(1)} />
    </AppShell>
  );
}

function LatestReport({ attempt, scoreChange }) {
  const { report } = attempt;
  return (
    <section className="border-b border-slate-200 py-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-semibold uppercase tracking-wide text-brand-700">Round {attempt.attempt_number} report</p>
          <h2 className="mt-1 text-xl font-bold text-slate-900">Your next steps</h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">{report.summary}</p>
          {scoreChange != null && <p className={`mt-2 text-sm font-semibold ${scoreChange >= 0 ? "text-emerald-700" : "text-amber-700"}`}>{scoreChange >= 0 ? "+" : ""}{scoreChange} points from your previous round</p>}
        </div>
        <p className="text-3xl font-bold tabular-nums text-slate-900">
          {report.score == null ? <span className="text-base font-semibold text-slate-500">Not scored</span> : <>{report.score}<span className="text-sm font-medium text-slate-500"> / 100</span></>}
        </p>
      </div>
      <div className="mt-5 grid gap-5 sm:grid-cols-3">
        <InsightList title="What is working" items={report.strengths} />
        <InsightList title="Practice next" items={report.growth_areas} />
        <InsightList title="Action plan" items={report.next_steps} />
      </div>
      {report.rubric && <RubricFeedback rubric={report.rubric} />}
      {attempt.answers?.length > 0 && <ol className="mt-6 space-y-5">
        {attempt.answers.map((item, index) => <li key={index} className="border-l-2 border-emerald-500 pl-4">
          <p className="text-xs font-semibold uppercase text-slate-500">Question {index + 1}</p>
          <p className="mt-1 text-sm font-semibold text-slate-800">{item.question}</p>
          <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-600">{item.answer}</p>
          <AnswerFeedback feedback={item.feedback} />
        </li>)}
      </ol>}
      <IntegritySummary integrity={report.integrity || attempt.live?.integrity} />
      <TranscriptView transcript={attempt.live?.transcript} />
    </section>
  );
}
