// Pure helpers that keep the interview report short and readable.

export const RUBRIC_LABELS = [
  ["relevance", "Relevance"],
  ["evidence", "Evidence"],
  ["structure", "Structure"],
  ["clarity", "Clarity"],
];

export function roundTone(score) {
  if (score == null) return { label: "Not scored", color: "#94a3b8", text: "text-slate-500", pill: "bg-slate-100 text-slate-600" };
  if (score >= 75) return { label: "Strong round", color: "#059669", text: "text-emerald-700", pill: "bg-emerald-100 text-emerald-800" };
  if (score >= 50) return { label: "Good start", color: "#d97706", text: "text-amber-700", pill: "bg-amber-100 text-amber-800" };
  return { label: "Needs work", color: "#e11d48", text: "text-rose-700", pill: "bg-rose-100 text-rose-800" };
}

export function topItems(items, limit) {
  const clean = (items || []).filter((item) => typeof item === "string" && item.trim());
  return { shown: clean.slice(0, limit), hidden: clean.slice(limit) };
}

export function nextSteps(report, limit = 3) {
  const seen = new Set();
  const steps = [];
  for (const item of [...(report?.growth_areas || []), ...(report?.next_steps || [])]) {
    const key = typeof item === "string" ? item.trim().toLowerCase() : "";
    if (!key || seen.has(key)) continue;
    seen.add(key);
    steps.push(item.trim());
  }
  return steps.slice(0, limit);
}

export function rubricBars(rubric) {
  if (!rubric) return [];
  return RUBRIC_LABELS.filter(([key]) => rubric[key]).map(([key, label]) => ({
    key,
    label,
    score: Math.max(0, Math.min(10, Number(rubric[key].score) || 0)),
    feedback: rubric[key].feedback || "",
  }));
}
