"use client";

import { useEffect, useState } from "react";
import { API_URL } from "@/lib/api";
import { useAuth } from "@/hooks/useAuth";
import { Logo } from "@/components/AppShell";
import { Button, ErrorBanner } from "@/components/ui";
import { TraceTree } from "@/components/TraceTree";
import { Horizon } from "@/components/Horizon";
import type { AuthResponse } from "@/types";

export default function LoginPage() {
  const { login } = useAuth();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  
  // Form fields
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const [error, setError] = useState("");
  const [loading, setLoading] = useState<"form" | "demo" | null>(null);
  const [demoEnabled, setDemoEnabled] = useState(false);

  useEffect(() => {
    fetch(`${API_URL}/api/auth/config`)
      .then((r) => (r.ok ? r.json() : { demo_enabled: false }))
      .then((c) => setDemoEnabled(!!c.demo_enabled))
      .catch(() => setDemoEnabled(false));
  }, []);

  async function authenticate(path: string, body?: object) {
    setError("");
    let res: Response;
    try {
      res = await fetch(`${API_URL}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
    } catch {
      throw new Error(`Cannot reach the RootTrace API at ${API_URL}. Start the backend and try again.`);
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Authentication failed");
    login(data as AuthResponse);
  }

  async function demo(role: "sre" | "dev") {
    setLoading("demo");
    try {
      await authenticate(`/api/auth/demo?role=${role}`);
    } catch (err: any) {
      setError(err.message);
      setLoading(null);
    }
  }

  async function handleSignIn(e: React.FormEvent) {
    e.preventDefault();
    setLoading("form");
    try {
      await authenticate("/api/auth/login", { email, password });
    } catch (err: any) {
      setError(err.message);
      setLoading(null);
    }
  }

  async function handleSignUp(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError("Please provide your name.");
      return;
    }
    setLoading("form");
    try {
      await authenticate("/api/auth/register", {
        name,
        email,
        password,
      });
    } catch (err: any) {
      setError(err.message);
      setLoading(null);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.35fr_1fr]">
      <section className="relative hidden flex-col justify-between gap-8 overflow-hidden p-12 lg:flex">
        <Horizon className="absolute inset-x-0 bottom-0 -z-10 h-2/3 w-full" />
        <Logo />
        <div>
          <h1 className="max-w-xl text-5xl font-semibold leading-[1.1] text-fg">Trace the outage back to its root.</h1>
          <p className="mt-4 max-w-lg text-base text-fg-2">
            RootTrace weighs deployments, Git diffs, logs and metrics, and shows the evidence behind every conclusion.
          </p>
          <TraceTree className="mt-10 w-full max-w-2xl" />
        </div>
        <p className="text-xs text-fg-3">Risky fixes wait for a person to approve them.</p>
      </section>

      <section className="glass relative flex flex-col justify-center overflow-hidden border-l px-4 py-10 sm:px-6 lg:py-12" style={{ borderColor: "var(--border)" }}>
        {/* The left panel is hidden below lg, so the headline and trace come here instead */}
        <div className="mx-auto mb-9 w-full max-w-md lg:hidden">
          <Logo />
          <h1 className="mt-7 text-3xl font-semibold leading-tight text-fg sm:text-4xl">Trace the outage back to its root.</h1>
          <p className="mt-3 text-sm text-fg-2 sm:text-base">
            RootTrace weighs deployments, Git diffs, logs and metrics, and shows the evidence behind every conclusion.
          </p>
          <TraceTree className="mt-8 w-full" />
        </div>

        <div className="card mx-auto w-full max-w-md p-5 sm:p-7">

          <div className="mb-6 flex gap-1">
            {([["signin", "Sign in"], ["signup", "Create account"]] as const).map(([value, text]) => (
              <button key={value} type="button" aria-pressed={mode === value}
                onClick={() => { setMode(value); setError(""); }}
                className={`btn btn-sm flex-1 ${mode === value ? "btn-secondary" : "btn-ghost"}`}>
                {text}
              </button>
            ))}
          </div>

          <h2 className="text-xl font-semibold text-fg">
            {mode === "signin" ? "Welcome back" : "Create your RootTrace account"}
          </h2>
          <p className="mt-1 text-sm text-fg-2">
            {mode === "signin"
              ? "Sign in to access your incidents and investigations."
              : "New accounts are developer accounts. An admin can grant SRE access."}
          </p>

          <div className="mt-6">
            {error && <ErrorBanner message={error} />}

            {mode === "signin" ? (
              <form onSubmit={handleSignIn} className="space-y-4">
                <div>
                  <label htmlFor="email" className="label">Email</label>
                  <input
                    id="email"
                    type="email"
                    autoComplete="email"
                    required
                    className="input"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@company.com"
                  />
                </div>
                <div>
                  <label htmlFor="password" className="label">Password</label>
                  <input
                    id="password"
                    type="password"
                    autoComplete="current-password"
                    required
                    className="input"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
                <Button type="submit" variant="primary" className="w-full" loading={loading === "form"} disabled={!!loading}>
                  Sign in
                </Button>
              </form>
            ) : (
              <form onSubmit={handleSignUp} className="space-y-4">
                <div>
                  <label htmlFor="name" className="label">Full Name</label>
                  <input
                    id="name"
                    type="text"
                    required
                    className="input"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Alex Vance or Sam Taylor"
                  />
                </div>
                <div>
                  <label htmlFor="signup-email" className="label">Email</label>
                  <input
                    id="signup-email"
                    type="email"
                    autoComplete="email"
                    required
                    className="input"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@company.com"
                  />
                </div>
                <div>
                  <label htmlFor="signup-password" className="label">Password</label>
                  <input
                    id="signup-password"
                    type="password"
                    autoComplete="new-password"
                    required
                    className="input"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Create a password"
                  />
                </div>

                <Button type="submit" variant="primary" className="w-full" loading={loading === "form"} disabled={!!loading}>
                  Create account
                </Button>
              </form>
            )}

            {demoEnabled && (
              <>
                <div className="my-6 flex items-center gap-3 text-xs text-fg-3">
                  <span className="h-px flex-1" style={{ background: "var(--border)" }} />
                  or try a demo
                  <span className="h-px flex-1" style={{ background: "var(--border)" }} />
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <Button
                    type="button"
                    variant="primary"
                    className="w-full text-xs"
                    onClick={() => demo("sre")}
                    loading={loading === "demo"}
                    disabled={!!loading}
                  >
                    Demo SRE
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full text-xs"
                    onClick={() => demo("dev")}
                    loading={loading === "demo"}
                    disabled={!!loading}
                  >
                    Demo developer
                  </Button>
                </div>
              </>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
