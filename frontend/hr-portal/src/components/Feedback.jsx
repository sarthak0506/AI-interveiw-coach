import { INTEGRITY_LABELS, describeIncidents } from "../live/callState";
import { nextSteps, roundTone, rubricBars } from "./reportView";
import { ArrowIcon, CheckIcon, ChevronIcon, ClampText, Panel, ScoreRing, ShortList } from "./ui";

/** A short, visual report for one practice round. */
export function RoundReport({ attempt, scoreChange = null, title }) {
  const report = attempt.report || {};
  const tone = roundTone(report.score);
  const bars = rubricBars(report.rubric);
  return (
    <div className="space-y-3">
      <div className="rounded-2xl border border-slate-200 bg-gradient-to-br from-white to-slate-50 p-5 shadow-panel">
        <div className="flex flex-col items-center gap-4 text-center sm:flex-row sm:text-left">
          <ScoreRing score={report.score} color={tone.color} size={88} />
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{title || `Round ${attempt.attempt_number} report`}</p>
            <div className="mt-0.5 flex flex-wrap items-center justify-center gap-2 sm:justify-start">
              <h2 className={`text-xl font-bold ${tone.text}`}>{tone.label}</h2>
              {scoreChange != null && (
                <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${scoreChange >= 0 ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}`}>
                  {scoreChange >= 0 ? "▲ +" : "▼ "}{scoreChange} vs last round
                </span>
              )}
            </div>
            <ClampText text={report.summary} className="mt-1 text-sm leading-6 text-slate-600" />
          </div>
        </div>
        {bars.length > 0 && (
          <div className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t border-slate-100 pt-4 sm:grid-cols-4">
            {bars.map((bar) => <MiniBar key={bar.key} label={bar.label} score={bar.score} feedback={bar.feedback} />)}
          </div>
        )}
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <Panel title="What worked" icon={<CheckIcon />} accent="emerald">
          <ShortList items={report.strengths} limit={2} dot="bg-emerald-500" />
        </Panel>
        <Panel title="Do next" icon={<ArrowIcon />} accent="brand">
          <ShortList items={nextSteps(report, 6)} limit={3} numbered badge="bg-brand-100 text-brand-700" />
        </Panel>
      </div>

      {attempt.answers?.length > 0 && (
        <div className="divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-panel">
          <h3 className="px-4 py-3 text-sm font-semibold text-slate-900">Your answers</h3>
          {attempt.answers.map((item, index) => <QuestionRow key={index} index={index} item={item} />)}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <IntegrityChips integrity={report.integrity || attempt.live?.integrity} />
      </div>
      <TranscriptView transcript={attempt.live?.transcript} />
    </div>
  );
}

function barColor(score) {
  if (score >= 7) return "#059669";
  if (score >= 5) return "#d97706";
  return "#e11d48";
}

function MiniBar({ label, score, feedback }) {
  return (
    <div title={feedback || undefined}>
      <div className="flex items-baseline justify-between text-xs">
        <span className="text-slate-600">{label}</span>
        <span className="font-semibold tabular-nums text-slate-900">{score}/10</span>
      </div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={10} aria-valuenow={score}>
        <div className="h-full rounded-full" style={{ width: `${score * 10}%`, backgroundColor: barColor(score) }} />
      </div>
    </div>
  );
}

function QuestionRow({ index, item }) {
  const feedback = item.feedback || {};
  const tone = roundTone(item.score);
  const bars = rubricBars(feedback.rubric);
  return (
    <details className="group">
      <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3 hover:bg-slate-50">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-700">Q{index + 1}</span>
        <span className="min-w-0 flex-1 truncate text-sm font-medium text-slate-800 group-open:whitespace-normal">{item.question}</span>
        <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-semibold tabular-nums ${tone.pill}`}>{item.score ?? "—"}/100</span>
        <ChevronIcon className="group-open:rotate-180" />
      </summary>
      <div className="space-y-3 px-4 pb-4 sm:pl-14">
        <div className="rounded-lg bg-slate-50 px-3 py-2">
          <p className="text-xs font-semibold text-slate-500">You said</p>
          <ClampText text={item.answer} className="text-sm italic leading-6 text-slate-700" />
        </div>
        {bars.length > 0 && (
          <div className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
            {bars.map((bar) => <MiniBar key={bar.key} label={bar.label} score={bar.score} feedback={bar.feedback} />)}
          </div>
        )}
        {feedback.improvements?.length > 0 && (
          <div>
            <p className="mb-1.5 text-xs font-semibold text-slate-500">Try next time</p>
            <ShortList items={feedback.improvements} limit={2} dot="bg-amber-500" />
          </div>
        )}
        {(feedback.example_answer || feedback.delivery_tip) && (
          <details className="rounded-lg border border-brand-100 bg-brand-50/60 px-3 py-2">
            <summary className="cursor-pointer text-xs font-semibold text-brand-700">See a stronger answer</summary>
            {feedback.example_answer && <p className="mt-2 text-sm leading-6 text-slate-700">{feedback.example_answer}</p>}
            {feedback.delivery_tip && <p className="mt-2 text-xs text-slate-600"><span className="font-semibold">Tip: </span>{feedback.delivery_tip}</p>}
          </details>
        )}
      </div>
    </details>
  );
}

export function IntegrityChips({ integrity }) {
  if (!integrity) return null;
  const counts = Object.entries(integrity.counts || {}).filter(([, count]) => count > 0);
  if (!counts.length) {
    return <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-800">✓ No integrity alerts</span>;
  }
  const times = describeIncidents(integrity);
  return (
    <>
      <span className="text-xs font-semibold text-slate-500">Integrity</span>
      {counts.map(([kind, count]) => {
        const label = INTEGRITY_LABELS[kind] || kind;
        const when = times.filter((row) => row.label === label).map((row) => `${row.at}${row.duration ? ` (${row.duration})` : ""}`);
        return (
          <span key={kind} title={when.length ? `At ${when.join(", ")}` : undefined}
            className="cursor-default rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-800">
            {label} ×{count}
          </span>
        );
      })}
      <span className="text-xs text-slate-400">Doesn't change your score.</span>
    </>
  );
}

export function TranscriptView({ transcript }) {
  if (!transcript?.length) return null;
  return (
    <details className="group rounded-2xl border border-slate-200 bg-white shadow-panel">
      <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-3 text-sm font-semibold text-slate-900">
        Full transcript
        <ChevronIcon className="group-open:rotate-180" />
      </summary>
      <ol className="max-h-80 space-y-2 overflow-y-auto border-t border-slate-100 px-4 py-3 text-sm leading-6">
        {transcript.map((line, index) => (
          <li key={index}>
            <span className={`font-semibold ${line.speaker === "bot" ? "text-brand-700" : "text-emerald-700"}`}>{line.speaker === "bot" ? "Interviewer" : "You"}: </span>
            <span className="text-slate-700">{line.text}</span>
          </li>
        ))}
      </ol>
    </details>
  );
}

export function AttemptHistory({ attempts }) {
  if (!attempts.length) return null;
  return (
    <section className="mt-8">
      <h2 className="text-sm font-semibold text-slate-900">Previous rounds</h2>
      <ol className="mt-3 space-y-2">
        {attempts.map((item) => {
          const tone = roundTone(item.score);
          return (
            <li key={item.id}>
              <details className="group rounded-2xl border border-slate-200 bg-white shadow-panel">
                <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3 text-sm">
                  <span className="flex-1 font-medium text-slate-800">Round {item.attempt_number}</span>
                  <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold tabular-nums ${tone.pill}`}>{item.score ?? "—"}/100</span>
                  <ChevronIcon className="group-open:rotate-180" />
                </summary>
                <div className="border-t border-slate-100 p-4">
                  <RoundReport attempt={item} title={`Round ${item.attempt_number}`} />
                </div>
              </details>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
