import { Clapperboard, Home, Laptop, LogOut } from "lucide-react";
import { NavLink, Outlet } from "react-router";
import { supabase } from "../lib/supabase";
import { LaptopLine } from "./LaptopLine";

const NAV = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/videos", label: "Videos", icon: Clapperboard, end: false },
  { to: "/laptop", label: "Laptop and settings", short: "Laptop", icon: Laptop, end: false },
];

function Logo() {
  return (
    <span className="flex items-center gap-2 font-display text-lg font-bold">
      <img src="/icon.svg" alt="" className="size-8" />
      Clipper
    </span>
  );
}

export function Layout() {
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[15rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-panel focus:p-3">
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-dvh flex-col gap-6 border-r border-line p-5 md:flex">
        <Logo />
        <nav aria-label="Main" className="flex flex-col gap-1">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex min-h-11 items-center gap-3 rounded-xl px-3 ${isActive ? "bg-raised text-ink" : "text-muted hover:text-ink"}`
              }
            >
              <Icon size={20} aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto flex flex-col gap-3 text-sm">
          <LaptopLine compact />
          <button
            type="button"
            onClick={() => supabase.auth.signOut()}
            className="flex min-h-11 items-center gap-3 rounded-xl px-3 text-muted hover:text-ink"
          >
            <LogOut size={18} aria-hidden /> Sign out
          </button>
        </div>
      </aside>

      <header className="flex items-center justify-between border-b border-line px-4 py-3 md:hidden">
        <Logo />
        <LaptopLine compact />
      </header>

      <main id="main" className="mx-auto w-full max-w-5xl px-4 pb-28 pt-6 md:px-10 md:pb-12 md:pt-10">
        <Outlet />
      </main>

      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-3 border-t border-line bg-panel pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {NAV.map(({ to, label, short, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              `flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs ${isActive ? "text-ink" : "text-muted"}`
            }
          >
            <Icon size={22} aria-hidden />
            {short ?? label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
