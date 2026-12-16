// Pure helpers for the dashboard and the create-practice page.

export function roleTitle(jdText) {
  const firstLine = (jdText || "").split("\n").map((line) => line.trim()).find(Boolean) || "Practice interview";
  return firstLine.length > 90 ? `${firstLine.slice(0, 89)}…` : firstLine;
}

export function dashboardStats(sessions) {
  const scores = (sessions || []).map((session) => session.match_score).filter((score) => typeof score === "number");
  return {
    practices: (sessions || []).length,
    bestMatch: scores.length ? Math.max(...scores) : null,
    averageMatch: scores.length ? Math.round(scores.reduce((sum, score) => sum + score, 0) / scores.length) : null,
  };
}

const STATUS_STYLES = {
  draft: { label: "Draft", className: "bg-amber-100 text-amber-800 ring-amber-200" },
  invited: { label: "Ready", className: "bg-sky-100 text-sky-800 ring-sky-200" },
  in_progress: { label: "In progress", className: "bg-indigo-100 text-indigo-800 ring-indigo-200" },
  completed: { label: "Completed", className: "bg-emerald-100 text-emerald-800 ring-emerald-200" },
};

export function statusStyle(status) {
  if (STATUS_STYLES[status]) return STATUS_STYLES[status];
  const words = String(status || "").replaceAll("_", " ");
  return { label: words.charAt(0).toUpperCase() + words.slice(1), className: "bg-slate-100 text-slate-700 ring-slate-200" };
}

export function createStep({ analysis, questions }) {
  if (!analysis) return 1;
  return (questions || []).some((question) => question.text?.trim()) ? 3 : 2;
}

export const ROUNDS = [
  { key: "screening", label: "Screening round", short: "Screening", questions: 5, description: "Intro, resume walkthrough, why this role and 2 quick skill checks." },
  { key: "hr", label: "HR round", short: "HR", questions: 5, description: "Intro, motivation, strengths and weaknesses, teamwork and career goals." },
  { key: "technical", label: "Technical round", short: "Technical", questions: 6, description: "Intro, then 5 technical questions from fundamentals to design." },
  { key: "full", label: "Full interview", short: "Full", questions: 8, description: "Intro, 2 HR questions, then 5 technical questions." },
];

export function roundInfo(key) {
  return ROUNDS.find((round) => round.key === key) || null;
}

/** A copy of the list with one item moved up (-1) or down (+1); the same list when it can't move. */
export function moveItem(list, index, delta) {
  const target = index + delta;
  if (target < 0 || target >= list.length) return list;
  const next = [...list];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}
