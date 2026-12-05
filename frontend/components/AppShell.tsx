"use client";

/**
 * AppShell
 * =========
 * Sidebar layout for every authenticated page: brand, navigation, signed-in
 * user and sign out. Redirects to /login when there is no session.
 * Collapses to a top bar with a menu button below the lg breakpoint.
 */

import { useEffect, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, BarChart2, CheckSquare, GitBranch, LogOut } from "lucide-react";
import clsx from "clsx";
import { useAuth } from "@/hooks/useAuth";

const NAV = [
  { href: "/dashboard", label: "Incidents", icon: Activity, match: ["/dashboard", "/investigation"] },
  { href: "/approvals", label: "Approvals", icon: CheckSquare, match: ["/approvals"] },
  { href: "/repositories", label: "Repositories", icon: GitBranch, match: ["/repositories"] },
  { href: "/evaluation", label: "Evaluation", icon: BarChart2, match: ["/evaluation"] },
];

export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 28 28" className="h-7 w-7" fill="none" strokeWidth="2" aria-hidden>
        <path d="M14 3v8l-7 6v8" stroke="var(--accent)" />
        <path d="M14 11l7 6v8" stroke="var(--violet)" />
        <path d="M14 0.5 17 3.5 14 6.5 11 3.5Z" fill="var(--accent)" />
      </svg>
      <span className="display text-xl font-bold text-fg">RootTrace</span>
    </div>
  );
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("");
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "";
  const { user, isLoading, isAuthenticated, logout } = useAuth();

  useEffect(() => {
    if (!isLoading && !isAuthenticated) window.location.replace("/login");
  }, [isLoading, isAuthenticated]);

  const isActive = (match: string[]) => match.some((m) => pathname === m || pathname.startsWith(m + "/"));

  const nav = (
    <nav className="flex gap-1" aria-label="Main">
      {NAV.map(({ href, label, icon: Icon, match }) => (
        <Link
          key={href}
          href={href}
          aria-current={isActive(match) ? "page" : undefined}
          className={clsx("btn", isActive(match) ? "btn-secondary" : "btn-ghost")}
        >
          <Icon className="h-4 w-4" style={{ color: isActive(match) ? "var(--accent)" : undefined }} />
          {label}
        </Link>
      ))}
    </nav>
  );

  const userBlock = user && (
    <div className="flex items-center gap-3">
      <div
        className="display flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-semibold"
        style={{ background: "var(--surface-3)", color: "var(--accent)" }}
      >
        {initials(user.name)}
      </div>
      <div className="hidden min-w-0 flex-1 sm:block lg:hidden xl:block">
        <div className="max-w-[13rem] truncate text-sm font-medium text-fg">{user.name}</div>
        <div className="text-xs text-fg-3">{user.role}</div>
      </div>
      <button onClick={logout} className="btn btn-ghost btn-sm" aria-label="Sign out" title="Sign out">
        <LogOut className="h-4 w-4" />
      </button>
    </div>
  );

  return (
    <div className="min-h-screen">
      <header className="glass sticky top-0 z-30 border-b" style={{ borderColor: "var(--border)" }}>
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-8 px-4 sm:px-6 lg:px-8">
          <Logo />
          <div className="hidden lg:block">{nav}</div>
          <div className="ml-auto">{userBlock}</div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl px-4 py-6 pb-28 sm:px-6 sm:py-8 lg:px-8 lg:pb-8">
        {isLoading || !isAuthenticated ? null : children}
      </main>

      {/* Phones and small tablets: thumb-reachable navigation */}
      <nav className="tabbar lg:hidden" aria-label="Main">
        {NAV.map(({ href, label, icon: Icon, match }) => (
          <Link key={href} href={href} aria-current={isActive(match) ? "page" : undefined}>
            <span className="tabbar-dot" aria-hidden />
            <Icon className="h-5 w-5" />
            {label}
          </Link>
        ))}
      </nav>
    </div>
  );
}
