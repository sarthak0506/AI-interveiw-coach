import { Link } from "react-router-dom";

/** Indigo-to-violet banner used at the top of the main pages. */
export default function PageHero({ title, subtitle, back, actions, stats, children }) {
  return (
    <section className="relative mb-8 overflow-hidden rounded-3xl bg-gradient-to-br from-brand-600 via-violet-600 to-fuchsia-600 p-6 text-white shadow-lift sm:p-8">
      <span className="pointer-events-none absolute -right-16 -top-20 h-64 w-64 rounded-full bg-white/10 blur-2xl" aria-hidden="true" />
      <span className="pointer-events-none absolute -bottom-24 left-1/3 h-56 w-56 rounded-full bg-fuchsia-300/20 blur-3xl" aria-hidden="true" />
      <div className="relative">
        {back && (
          <Link to={back.to} className="inline-flex items-center gap-1 text-sm font-medium text-indigo-100 hover:text-white">
            ← {back.label}
          </Link>
        )}
        <div className={`flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between ${back ? "mt-3" : ""}`}>
          <div className="max-w-2xl">
            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
            {subtitle && <p className="mt-2 text-sm leading-6 text-indigo-100 sm:text-base">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
        </div>
        {stats?.length > 0 && (
          <dl className="mt-6 grid grid-cols-3 gap-2 sm:flex sm:flex-wrap sm:gap-3">
            {stats.map((stat) => (
              <div key={stat.label} className="rounded-2xl bg-white/15 px-4 py-3 ring-1 ring-white/20 backdrop-blur">
                <dt className="text-[11px] font-semibold uppercase tracking-wider text-indigo-100">{stat.label}</dt>
                <dd className="mt-0.5 text-xl font-bold tabular-nums">{stat.value}</dd>
              </div>
            ))}
          </dl>
        )}
        {children}
      </div>
    </section>
  );
}
