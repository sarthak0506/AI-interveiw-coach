import { useState } from "react";

import { topItems } from "./reportView";

export function ScoreRing({ score, color, size = 96 }) {
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const value = score == null ? 0 : Math.max(0, Math.min(100, score));
  return (
    <svg viewBox="0 0 128 128" width={size} height={size} className="shrink-0" role="img"
      aria-label={score == null ? "Not scored" : `Score ${value} out of 100`}>
      <circle cx="64" cy="64" r={radius} fill="none" stroke="#e2e8f0" strokeWidth="12" />
      {score != null && (
        <circle cx="64" cy="64" r={radius} fill="none" stroke={color} strokeWidth="12" strokeLinecap="round"
          strokeDasharray={`${(circumference * value) / 100} ${circumference}`} transform="rotate(-90 64 64)" />
      )}
      <text x="64" y="68" textAnchor="middle" fontSize="34" fontWeight="700" fill="#0f172a">{score == null ? "—" : value}</text>
      <text x="64" y="90" textAnchor="middle" fontSize="12" fill="#64748b">/ 100</text>
    </svg>
  );
}

/** Long AI text: show two lines, with a More/Less toggle. */
export function ClampText({ text, className = "" }) {
  const [open, setOpen] = useState(false);
  if (!text) return null;
  const long = text.length > 140;
  return (
    <div className={className}>
      <p className={open || !long ? "" : "line-clamp-2"}>{text}</p>
      {long && (
        <button type="button" onClick={() => setOpen((value) => !value)} className="mt-0.5 text-xs font-semibold text-brand-700 hover:underline">
          {open ? "Less" : "More"}
        </button>
      )}
    </div>
  );
}

/** A few short items; the rest behind "+N more". */
export function ShortList({ items, limit = 3, numbered = false, dot = "bg-slate-400", badge = "bg-slate-100 text-slate-700" }) {
  const [open, setOpen] = useState(false);
  const { shown, hidden } = topItems(items, limit);
  if (!shown.length) return <p className="text-sm text-slate-500">Nothing to note.</p>;
  const visible = open ? [...shown, ...hidden] : shown;
  return (
    <div>
      <ol className="space-y-2 text-sm leading-5 text-slate-700">
        {visible.map((item, index) => (
          <li key={item} className="flex gap-2.5">
            {numbered
              ? <span className={`mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold ${badge}`}>{index + 1}</span>
              : <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${dot}`} aria-hidden="true" />}
            <span>{item}</span>
          </li>
        ))}
      </ol>
      {hidden.length > 0 && (
        <button type="button" onClick={() => setOpen((value) => !value)} className="mt-2 text-xs font-semibold text-brand-700 hover:underline">
          {open ? "Show less" : `+${hidden.length} more`}
        </button>
      )}
    </div>
  );
}

const ACCENTS = {
  emerald: { bar: "bg-emerald-500", badge: "bg-emerald-100 text-emerald-700" },
  amber: { bar: "bg-amber-500", badge: "bg-amber-100 text-amber-700" },
  brand: { bar: "bg-brand-600", badge: "bg-brand-100 text-brand-700" },
};

/** A small titled card with a colored top bar and icon. */
export function Panel({ title, icon, accent = "brand", children }) {
  const style = ACCENTS[accent];
  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-white p-4 shadow-panel">
      <span className={`absolute inset-x-0 top-0 h-1 ${style.bar}`} aria-hidden="true" />
      <div className="mb-3 flex items-center gap-2">
        <span className={`flex h-7 w-7 items-center justify-center rounded-full ${style.badge}`}>{icon}</span>
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      </div>
      {children}
    </div>
  );
}

const iconProps = { width: 15, height: 15, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2.5, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true };
export const CheckIcon = () => <svg {...iconProps}><path d="M5 12l5 5L20 7" /></svg>;
export const ArrowIcon = () => <svg {...iconProps}><path d="M7 17L17 7M9 7h8v8" /></svg>;
export const BookIcon = () => <svg {...iconProps}><path d="M4 19V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM8 7h7" /></svg>;
export const ChevronIcon = ({ className = "" }) => (
  <svg {...iconProps} className={`shrink-0 text-slate-400 transition ${className}`}><path d="M6 9l6 6 6-6" /></svg>
);
