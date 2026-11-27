import { INTEGRITY_LABELS, describeIncidents } from "../live/callState";

export function InsightList({ title, items }) {
  return <div><h3 className="text-sm font-semibold text-slate-800">{title}</h3>{items?.length ? <ul className="mt-2 space-y-1.5 text-sm leading-5 text-slate-600">{items.map((item) => <li key={item}>{item}</li>)}</ul> : <p className="mt-2 text-sm text-slate-500">No notes yet.</p>}</div>;
}

export function AnswerFeedback({ feedback }) {
  if (!feedback) return null;
  return <div className="mt-3 border-l-2 border-brand-500 bg-slate-50 px-3 py-3">
    <p className="text-sm font-semibold text-slate-800">Practice score: {feedback.score} / 100</p>
    <RubricFeedback rubric={feedback.rubric} />
    <div className="mt-2 grid gap-3 sm:grid-cols-2"><InsightList title="Strong points" items={feedback.strengths} /><InsightList title="Try next time" items={feedback.improvements} /></div>
    {feedback.example_answer && <p className="mt-3 text-sm leading-6 text-slate-600"><span className="font-semibold text-slate-700">Example structure: </span>{feedback.example_answer}</p>}
    {feedback.delivery_tip && <p className="mt-2 text-sm text-slate-600"><span className="font-semibold text-slate-700">Tip: </span>{feedback.delivery_tip}</p>}
  </div>;
}

export function RubricFeedback({ rubric }) {
  const dimensions = [
    ["relevance", "Role relevance"],
    ["evidence", "Specific evidence"],
    ["structure", "Answer structure"],
    ["clarity", "Clarity"],
  ];
  if (!rubric || !dimensions.some(([key]) => rubric[key])) {
    return <p className="mt-3 text-xs text-slate-500">Rubric breakdown is not available for this round.</p>;
  }
  return <div className="mt-4" aria-label="Answer scoring rubric">
    <p className="mb-3 text-xs text-slate-500">Each dimension is scored from 0 to 10 and contributes equally to your practice score.</p>
    <div className="grid gap-x-5 gap-y-3 sm:grid-cols-2">
    {dimensions.map(([key, label]) => {
      const item = rubric[key];
      if (!item) return null;
      const score = Math.max(0, Math.min(10, Number(item.score) || 0));
      return <div key={key}>
        <div className="flex items-baseline justify-between gap-2 text-xs">
          <span className="font-semibold text-slate-700">{label}</span>
          <span className="shrink-0 tabular-nums text-slate-600">{score} / 10</span>
        </div>
        <div className="mt-1.5 h-1.5 bg-slate-200" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={10} aria-valuenow={score}>
          <div className="h-full bg-brand-600" style={{ width: `${score * 10}%` }} />
        </div>
        {item.feedback && <p className="mt-1.5 text-xs leading-5 text-slate-600">{item.feedback}</p>}
      </div>;
    })}
    </div>
  </div>;
}

export function AttemptHistory({ attempts }) {
  if (!attempts.length) return null;
  return <div className="mt-6 border-t border-slate-200 pt-5"><h3 className="text-sm font-semibold text-slate-900">Previous rounds</h3><ol className="mt-3 space-y-3">{attempts.map((item) => <li key={item.id} className="border-b border-slate-200 pb-3 last:border-0"><details><summary className="flex cursor-pointer list-none items-baseline justify-between gap-3 text-sm"><span className="font-medium text-slate-700">Round {item.attempt_number}</span><span className="font-bold tabular-nums text-slate-900">{item.score == null ? "Not scored" : `${item.score} / 100`}</span></summary>{item.report?.summary && <p className="mt-2 text-sm leading-5 text-slate-600">{item.report.summary}</p>}<RubricFeedback rubric={item.report?.rubric} /><div className="mt-3 space-y-4">{(item.answers || []).map((saved, index) => <div key={`${item.id}-${index}`}><p className="text-xs font-semibold text-slate-700">Q{index + 1}: {saved.question}</p><AnswerFeedback feedback={saved.feedback} /></div>)}</div><IntegritySummary integrity={item.report?.integrity || item.live?.integrity} /><TranscriptView transcript={item.live?.transcript} /></details></li>)}</ol></div>;
}


export function IntegritySummary({ integrity }) {
  if (!integrity) return null;
  const counts = integrity.counts || {};
  const total = Object.values(counts).reduce((sum, value) => sum + value, 0);
  return <div className="mt-4" aria-label="Interview integrity">
    <h3 className="text-sm font-semibold text-slate-800">Integrity</h3>
    {total === 0
      ? <p className="mt-1 text-sm text-slate-600">No alerts during this interview.</p>
      : <ul className="mt-2 grid gap-1 text-sm text-slate-700 sm:grid-cols-2">
        {Object.entries(counts).map(([kind, count]) => <li key={kind} className="flex justify-between gap-3 border-b border-slate-100 py-1"><span>{INTEGRITY_LABELS[kind] || kind}</span><span className="font-semibold tabular-nums">{count}</span></li>)}
      </ul>}
    {total > 0 && <details className="mt-2 text-sm">
      <summary className="cursor-pointer text-xs font-semibold text-slate-600">When they happened</summary>
      <ol className="mt-1 space-y-0.5 text-xs text-slate-600">
        {describeIncidents(integrity).map((row, index) => <li key={index} className="tabular-nums">{row.at} · {row.label}{row.duration ? ` (${row.duration})` : ""}</li>)}
      </ol>
    </details>}
    <p className="mt-1 text-xs text-slate-500">Alerts are shown for transparency and do not change your score.</p>
  </div>;
}

export function TranscriptView({ transcript }) {
  if (!transcript?.length) return null;
  const label = (speaker) => (speaker === "bot" ? "Interviewer" : "You");
  return <details className="mt-4">
    <summary className="cursor-pointer text-sm font-semibold text-slate-800">Full transcript</summary>
    <ol className="mt-2 space-y-2 text-sm leading-6">
      {transcript.map((line, index) => <li key={index}><span className="font-semibold text-slate-700">{label(line.speaker)}: </span><span className="text-slate-600">{line.text}</span></li>)}
    </ol>
  </details>;
}
