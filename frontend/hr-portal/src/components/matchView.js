// Pure helpers for the resume-match charts (score ring and skills donut).

export const SKILL_STYLES = {
  matched: { label: "Matched", color: "#059669", chip: "border-emerald-200 bg-emerald-50 text-emerald-800", icon: "●" },
  partial: { label: "Partial", color: "#d97706", chip: "border-amber-200 bg-amber-50 text-amber-800", icon: "◐" },
  missing: { label: "Missing", color: "#e11d48", chip: "border-rose-200 bg-rose-50 text-rose-800", icon: "○" },
};
const ORDER = ["matched", "partial", "missing"];

export function matchTone(score) {
  if (score >= 75) return { label: "Strong match", color: "#059669", text: "text-emerald-700" };
  if (score >= 50) return { label: "Partial match", color: "#d97706", text: "text-amber-700" };
  return { label: "Early match", color: "#e11d48", text: "text-rose-700" };
}

export function skillCounts(skills) {
  const counts = { matched: 0, partial: 0, missing: 0, total: 0 };
  for (const skill of skills || []) {
    if (skill?.status in SKILL_STYLES) {
      counts[skill.status] += 1;
      counts.total += 1;
    }
  }
  return counts;
}

export function donutSegments(counts) {
  if (!counts.total) return [];
  let start = 0;
  return ORDER.filter((key) => counts[key] > 0).map((key) => {
    const fraction = counts[key] / counts.total;
    const segment = { key, value: counts[key], fraction, start };
    start += fraction;
    return segment;
  });
}
