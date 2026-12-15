import { SKILL_STYLES, donutSegments, matchTone, skillCounts } from "./matchView";
import { ArrowIcon, BookIcon, CheckIcon, ClampText, Panel, ScoreRing, ShortList } from "./ui";

const STATUS_ORDER = { matched: 0, partial: 1, missing: 2 };

export default function MatchOverview({ score, report }) {
  if (score == null && !report) return null;
  const skills = report?.skills || [];
  const counts = skillCounts(skills);
  const tone = matchTone(score ?? 0);

  return (
    <section aria-label="Resume match" className="space-y-3">
      <div className={`grid gap-3 ${counts.total ? "lg:grid-cols-2" : ""}`}>
        <div className="flex items-center gap-4 rounded-2xl border border-slate-200 bg-gradient-to-br from-white to-brand-50 p-4 shadow-panel">
          {score != null && <ScoreRing score={score} color={tone.color} size={84} />}
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Resume match</p>
            <h2 className={`text-lg font-bold ${tone.text}`}>{tone.label}</h2>
            <ClampText text={report?.summary} className="mt-0.5 text-sm leading-5 text-slate-600" />
          </div>
        </div>
        {counts.total > 0 && <SkillsCard skills={skills} counts={counts} />}
      </div>

      {report && (
        <div className="grid gap-3 md:grid-cols-3">
          <Panel title="Strengths" icon={<CheckIcon />} accent="emerald">
            <ShortList items={report.strengths} limit={3} dot="bg-emerald-500" />
          </Panel>
          <Panel title="Skills to build" icon={<ArrowIcon />} accent="amber">
            <ShortList items={report.gaps} limit={3} dot="bg-amber-500" />
          </Panel>
          <Panel title="Study plan" icon={<BookIcon />} accent="brand">
            <ShortList items={report.study_plan} limit={3} numbered badge="bg-brand-100 text-brand-700" />
          </Panel>
        </div>
      )}
    </section>
  );
}

function SkillsCard({ skills, counts }) {
  const sorted = [...skills].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]);
  return (
    <div className="flex gap-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-panel">
      <SkillsDonut counts={counts} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <h3 className="text-sm font-semibold text-slate-900">Skills coverage</h3>
          <p className="text-xs text-slate-500">
            {Object.entries(SKILL_STYLES).map(([key, style], index) => (
              <span key={key}>
                {index > 0 && " · "}
                <span className="inline-block h-2 w-2 rounded-sm align-middle" style={{ backgroundColor: style.color }} aria-hidden="true" />
                {" "}{counts[key]} {style.label.toLowerCase()}
              </span>
            ))}
          </p>
        </div>
        <ul className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Skills">
          {sorted.map((skill) => {
            const style = SKILL_STYLES[skill.status];
            return (
              <li key={skill.name} title={skill.evidence || `${style.label} in your resume`}
                className={`inline-flex cursor-default items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${style.chip}`}>
                <span aria-hidden="true">{style.icon}</span>
                {skill.name}
                <span className="sr-only"> ({style.label})</span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

function SkillsDonut({ counts }) {
  const radius = 46;
  const circumference = 2 * Math.PI * radius;
  const segments = donutSegments(counts);
  const gap = segments.length > 1 ? 3 : 0;
  return (
    <svg viewBox="0 0 120 120" width={84} height={84} className="shrink-0" role="img"
      aria-label={`Skills coverage: ${counts.matched} matched, ${counts.partial} partial, ${counts.missing} missing`}>
      <circle cx="60" cy="60" r={radius} fill="none" stroke="#f1f5f9" strokeWidth="16" />
      {segments.map((segment) => (
        <circle key={segment.key} cx="60" cy="60" r={radius} fill="none" strokeWidth="16"
          stroke={SKILL_STYLES[segment.key].color}
          strokeDasharray={`${Math.max(0, segment.fraction * circumference - gap)} ${circumference}`}
          strokeDashoffset={-segment.start * circumference} transform="rotate(-90 60 60)" />
      ))}
      <text x="60" y="62" textAnchor="middle" fontSize="28" fontWeight="700" fill="#0f172a">{counts.total}</text>
      <text x="60" y="82" textAnchor="middle" fontSize="12" fill="#64748b">skills</text>
    </svg>
  );
}
