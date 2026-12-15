import { Link, NavLink, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

const LINKS = [
  { to: "/dashboard", label: "My practice" },
  { to: "/sessions/new", label: "New practice" },
  { to: "/analytics", label: "Analytics" },
];

export default function AppShell({ children }) {
  const { logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  const navClass = ({ isActive }) =>
    `whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium transition ${
      isActive ? "bg-white/15 text-white shadow-inner" : "text-indigo-200 hover:bg-white/10 hover:text-white"
    }`;

  return (
    <div className="min-h-screen">
      <header className="bg-gradient-to-r from-brand-950 via-brand-900 to-violet-900 text-white shadow-lg">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
          <div className="flex items-center gap-8">
            <Link to="/dashboard" className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-fuchsia-500 text-sm font-black shadow-glow" aria-hidden="true">AI</span>
              <span className="leading-tight">
                <span className="block text-base font-bold">Interview Coach</span>
                <span className="block text-[11px] font-medium text-indigo-300">Student workspace</span>
              </span>
            </Link>
            <nav className="hidden items-center gap-1 sm:flex" aria-label="Main">
              {LINKS.map((link) => <NavLink key={link.to} to={link.to} className={navClass}>{link.label}</NavLink>)}
            </nav>
          </div>
          <button type="button" onClick={handleLogout}
            className="rounded-xl border border-white/25 px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-white/10">
            Log out
          </button>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-4 pb-2 sm:hidden" aria-label="Main">
          {LINKS.map((link) => <NavLink key={link.to} to={link.to} className={navClass}>{link.label}</NavLink>)}
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:px-8">{children}</main>
    </div>
  );
}
