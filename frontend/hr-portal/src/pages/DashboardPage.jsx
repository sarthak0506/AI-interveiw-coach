import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { fetchJson } from "../api/client";
import AppShell from "../components/AppShell";
import PageHero from "../components/PageHero";
import { matchTone } from "../components/matchView";
import { dashboardStats, roleTitle, roundInfo, statusStyle } from "../components/sessionView";
import { ScoreRing } from "../components/ui";
import { useAuth } from "../context/AuthContext";

export default function DashboardPage() {
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [accountAction, setAccountAction] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { logout } = useAuth();
  const newSessionId = location.state?.sessionId;

  useEffect(() => {
    let active = true;
    fetchJson("/sessions")
      .then((data) => {
        if (active) setSessions(data);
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
  }, []);

  const exportData = async () => {
    try {
      setAccountAction(true);
      const data = await fetchJson("/auth/me/export");
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "interview-practice-data.json";
      link.click();
      URL.revokeObjectURL(url);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setAccountAction(false);
    }
  };

  const deleteAccount = async () => {
    if (!window.confirm("Delete your account, resumes, interviews, answers, and feedback? This cannot be undone.")) return;
    setAccountAction(true);
    try {
      await fetchJson("/auth/me", { method: "DELETE" });
      logout();
      navigate("/register", { replace: true });
    } catch (requestError) {
      setError(requestError.message);
      setAccountAction(false);
    }
  };

  const stats = dashboardStats(sessions);

  return (
    <AppShell>
      <PageHero
        title="Your practice"
        subtitle="Prepare for roles, practice your answers, and follow your progress."
        actions={<Link to="/sessions/new" className="btn-light"><PlusIcon /> Start new practice</Link>}
        stats={loading ? [] : [
          { label: "Practices", value: stats.practices },
          { label: "Best match", value: stats.bestMatch ?? "—" },
          { label: "Average match", value: stats.averageMatch ?? "—" },
        ]}
      />

      {newSessionId && (
        <div className="mb-6 flex flex-col justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 sm:flex-row sm:items-center">
          <div className="min-w-0">
            <p className="font-semibold text-emerald-900">Practice plan created</p>
            <p className="mt-1 text-sm text-emerald-800">Your new interview is saved in this account.</p>
          </div>
          <Link to={`/practice/${newSessionId}`} className="btn-secondary shrink-0">Open practice</Link>
        </div>
      )}

      {error && (
        <div role="alert" className="mb-6 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
      )}

      {loading ? (
        <div className="rounded-2xl bg-white p-8 text-center text-sm text-slate-500 shadow-panel">Loading your practice…</div>
      ) : sessions.length === 0 ? (
        <div className="rounded-3xl border-2 border-dashed border-brand-200 bg-white px-6 py-14 text-center shadow-panel">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-fuchsia-500 text-white shadow-glow"><PlusIcon size={26} /></span>
          <h2 className="mt-4 text-lg font-bold text-slate-900">No practice interviews yet</h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-slate-600">Upload a job description and your resume to build your first role-specific practice interview.</p>
          <Link to="/sessions/new" className="btn-primary mt-5">Create a practice interview</Link>
        </div>
      ) : (
        <>
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">Your interviews</h2>
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {sessions.map((session) => <SessionCard key={session.id} session={session} />)}
            <Link to="/sessions/new"
              className="group flex min-h-56 flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed border-brand-200 bg-white/60 p-5 text-center transition hover:border-brand-400 hover:bg-white">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-100 text-brand-700 transition group-hover:bg-gradient-to-br group-hover:from-brand-500 group-hover:to-fuchsia-500 group-hover:text-white"><PlusIcon size={22} /></span>
              <span className="font-semibold text-slate-800">Start a new practice</span>
              <span className="text-xs text-slate-500">New role, new questions</span>
            </Link>
          </div>
        </>
      )}

      <section className="mt-10 flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-panel sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Your data</h2>
          <p className="text-xs text-slate-500">Download everything you've saved, or delete your account and all practice data.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={exportData} disabled={accountAction} className="btn-secondary py-2">Export my data</button>
          <button type="button" onClick={deleteAccount} disabled={accountAction}
            className="inline-flex items-center justify-center rounded-xl border border-red-200 bg-white px-4 py-2 text-sm font-semibold text-red-700 transition hover:bg-red-50 disabled:opacity-60">
            Delete account
          </button>
        </div>
      </section>
    </AppShell>
  );
}

function SessionCard({ session }) {
  const status = statusStyle(session.status);
  const round = roundInfo(session.round_type);
  const tone = matchTone(session.match_score ?? 0);
  const createdAt = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(session.created_at));
  const description = session.jd_text.split("\n").slice(1).join(" ").trim();

  return (
    <article className="group relative flex flex-col overflow-hidden rounded-2xl bg-white p-5 shadow-panel ring-1 ring-slate-200 transition hover:-translate-y-0.5 hover:shadow-lift">
      <span className="absolute inset-x-0 top-0 h-1.5 bg-gradient-to-r from-brand-500 via-violet-500 to-fuchsia-500" aria-hidden="true" />
      <div className="flex items-center justify-between gap-3">
        <span className="flex flex-wrap gap-1.5">
          <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${status.className}`}>{status.label}</span>
          {round && <span className="rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-800 ring-1 ring-violet-200">{round.label}</span>}
        </span>
        <span className="text-xs text-slate-500">{createdAt}</span>
      </div>
      <div className="mt-4 flex items-center gap-4">
        {session.match_score != null
          ? <ScoreRing score={session.match_score} color={tone.color} size={64} />
          : <span className="flex h-16 w-16 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs text-slate-500">No match</span>}
        <div className="min-w-0">
          <h3 className="truncate text-base font-bold text-slate-900">{roleTitle(session.jd_text)}</h3>
          {session.match_score != null && <p className={`text-sm font-semibold ${tone.text}`}>{tone.label}</p>}
        </div>
      </div>
      {description && <p className="mt-3 line-clamp-2 text-sm leading-6 text-slate-600">{description}</p>}
      <Link to={`/practice/${session.id}`} className="btn-primary mt-5 w-full">
        Open practice <span aria-hidden="true">→</span>
      </Link>
    </article>
  );
}

function PlusIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true">
      <path d="M12 5v14M5 12h14" />
    </svg>
  );
}
