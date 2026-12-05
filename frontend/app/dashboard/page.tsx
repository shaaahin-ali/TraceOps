"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ChevronDown, Plus, Search, Zap } from "lucide-react";
import { api } from "@/lib/api";
import { AppShell } from "@/components/AppShell";
import { SeverityBadge, StatusBadge } from "@/components/Badge";
import { confidenceColor } from "@/components/ConfidenceBar";
import { TraceTree } from "@/components/TraceTree";
import {
  Button, EmptyState, ErrorBanner, Modal, PageHeader, SkeletonRows, StatCard, timeAgo,
} from "@/components/ui";
import type { Incident, SimulationScenario } from "@/types";

const FILTERS = ["ALL", "OPEN", "INVESTIGATING", "RESOLVED"] as const;
type Filter = (typeof FILTERS)[number];

const SEVERITY_ORDER: Record<string, number> = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };

// ── Simulate outage menu ──────────────────────────────────────

function SimulateMenu({ onSimulated }: { onSimulated: (inc: Incident) => void }) {
  const [open, setOpen] = useState(false);
  const [scenarios, setScenarios] = useState<SimulationScenario[]>([]);
  const [running, setRunning] = useState<string | null>(null);
  const [error, setError] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open || scenarios.length) return;
    api.getScenarios().then(setScenarios).catch((e) => setError(e.message));
  }, [open, scenarios.length]);

  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const options: { key: string; name: string; summary: string; severity?: string }[] = scenarios.length
    ? [...scenarios, { key: "random", name: "Random scenario", summary: "Pick one of the above at random." }]
    : [];

  async function run(key: string) {
    setRunning(key);
    setError("");
    try {
      onSimulated(await api.simulate(key));
    } catch (e: any) {
      setError(e.message);
      setRunning(null);
    }
  }

  return (
    <div className="relative" ref={ref}>
      <Button className="shrink-0" icon={<Zap className="h-4 w-4" />} onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="menu">
        Simulate outage <ChevronDown className="h-3.5 w-3.5 text-fg-3" />
      </Button>
      {open && (
        <div
          role="menu"
          className="card animate-fade-up absolute right-0 z-40 mt-2 w-[min(20rem,calc(100vw-2rem))] p-1.5"
          style={{ boxShadow: "var(--shadow)" }}
        >
          <div className="px-2.5 pb-1.5 pt-1 text-xs text-fg-3">
            Injects a realistic deploy, logs and metrics, then starts an investigation.
          </div>
          {error && <div className="px-2.5 py-2 text-xs" style={{ color: "var(--danger)" }}>{error}</div>}
          {!scenarios.length && !error && <div className="px-2.5 py-3 text-xs text-fg-3">Loading scenarios…</div>}
          {options.map((s) => (
            <button
              key={s.key}
              role="menuitem"
              disabled={!!running}
              onClick={() => run(s.key)}
              className="flex w-full items-start gap-3 rounded-sm px-2.5 py-2 text-left transition-colors hover:bg-surface-3 disabled:opacity-60"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 text-sm font-medium text-fg">
                  {s.name}
                  {running === s.key && <span className="spinner" style={{ color: "var(--accent)" }} />}
                </div>
                <div className="mt-0.5 text-xs text-fg-2">{s.summary}</div>
              </div>
              {s.severity && <SeverityBadge severity={s.severity} />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// ── New incident form ─────────────────────────────────────────

function NewIncidentModal({ open, onClose, onCreated }: {
  open: boolean; onClose: () => void; onCreated: (inc: Incident) => void;
}) {
  const [form, setForm] = useState({ title: "", description: "", service: "payment-api", severity: "HIGH", incident_time: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      const inc = await api.createIncident({
        ...form,
        incident_time: form.incident_time ? new Date(form.incident_time).toISOString() : new Date().toISOString(),
      } as Partial<Incident>);
      await api.startInvestigation(inc.id);
      onCreated(inc);
    } catch (err: any) {
      setError(err.message);
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Open an investigation"
      width={560}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button variant="primary" type="submit" form="new-incident" loading={saving}>Start investigation</Button>
        </>
      }
    >
      {error && <ErrorBanner message={error} />}
      <form id="new-incident" onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label className="label" htmlFor="f-title">Title</label>
          <input id="f-title" className="input" required value={form.title} onChange={set("title")}
            placeholder="Checkout latency above 600ms since 10:20 UTC" />
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="f-desc">What are you seeing?</label>
          <textarea id="f-desc" className="input" rows={4} required value={form.description} onChange={set("description")}
            placeholder="Symptoms, when they started, anything that changed recently." />
        </div>
        <div>
          <label className="label" htmlFor="f-service">Service</label>
          <input id="f-service" className="input code" required value={form.service} onChange={set("service")}
            pattern="[a-z0-9][a-z0-9._\-]*" title="Lowercase service name, e.g. payment-api" />
        </div>
        <div>
          <label className="label" htmlFor="f-sev">Severity</label>
          <select id="f-sev" className="input" value={form.severity} onChange={set("severity")}>
            {["CRITICAL", "HIGH", "MEDIUM", "LOW"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="f-time">Started at (local time, optional)</label>
          <input id="f-time" type="datetime-local" className="input" value={form.incident_time} onChange={set("incident_time")} />
        </div>
      </form>
    </Modal>
  );
}

// ── Page ──────────────────────────────────────────────────────

export default function Dashboard() {
  const router = useRouter();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<Filter>("ALL");
  const [query, setQuery] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const load = useCallback(async () => {
    try {
      setIncidents(await api.getIncidents());
      setError("");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Keep the list fresh while anything is being investigated
  const anyActive = incidents.some((i) => i.status === "INVESTIGATING");
  useEffect(() => {
    if (!anyActive) return;
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [anyActive, load]);

  const counts = useMemo(() => ({
    ALL: incidents.length,
    OPEN: incidents.filter((i) => i.status === "OPEN").length,
    INVESTIGATING: incidents.filter((i) => i.status === "INVESTIGATING").length,
    RESOLVED: incidents.filter((i) => i.status === "RESOLVED" || i.status === "CLOSED").length,
  }), [incidents]);

  const highSeverity = incidents.filter((i) => ["HIGH", "CRITICAL"].includes(i.severity) && i.status !== "RESOLVED").length;
  const scored = incidents.filter((i) => i.confidence_score != null);
  const avgConfidence = scored.length ? scored.reduce((a, i) => a + (i.confidence_score ?? 0), 0) / scored.length : null;

  const visible = incidents
    .filter((i) => filter === "ALL" || i.status === filter || (filter === "RESOLVED" && i.status === "CLOSED"))
    .filter((i) => !query || `${i.title} ${i.service}`.toLowerCase().includes(query.toLowerCase()))
    .sort((a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9) ||
      +new Date(b.created_at) - +new Date(a.created_at));

  const open = (inc: Incident) => router.push(`/investigation/${inc.id}`);

  return (
    <AppShell>
      <PageHeader
        title="Incidents"
        description="Every incident is investigated against deployments, Git history, logs and metrics."
        actions={
          <>
            <SimulateMenu onSimulated={open} />
            <Button variant="primary" className="shrink-0" icon={<Plus className="h-4 w-4" />} onClick={() => setShowCreate(true)}>
              New incident
            </Button>
          </>
        }
      />

      {error && <ErrorBanner message={error} onRetry={load} />}

      <div className="card mb-3 flex flex-col items-center gap-5 overflow-hidden px-4 py-5 sm:px-5 lg:flex-row lg:gap-6 lg:px-6">
        <div className="max-w-xs text-center lg:text-left">
          <h2 className="text-lg font-semibold text-fg">From symptom to cause</h2>
          <p className="mt-1 text-sm text-fg-2">Each investigation tests several branches and keeps the one the evidence supports. This is an example trace.</p>
        </div>
        <TraceTree className="w-full max-w-2xl lg:ml-auto" />
      </div>

      <div className="mb-6 grid grid-cols-2 gap-2.5 sm:gap-3 md:grid-cols-4">
        <StatCard label="Total incidents" value={loading ? "–" : counts.ALL} />
        <StatCard label="Under investigation" value={loading ? "–" : counts.INVESTIGATING} tone={counts.INVESTIGATING ? "accent" : "neutral"} />
        <StatCard label="Open high severity" value={loading ? "–" : highSeverity} tone={highSeverity ? "danger" : "neutral"} />
        <StatCard
          label="Avg. root-cause confidence"
          value={avgConfidence == null ? "–" : `${avgConfidence.toFixed(0)}`}
          hint={avgConfidence == null ? "No completed investigations" : "out of 100"}
          tone={avgConfidence == null ? "neutral" : avgConfidence >= 80 ? "success" : "accent"}
        />
      </div>

      <div className="mb-3 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="scroll-x -mx-4 gap-1 px-4 sm:mx-0 sm:px-0" role="tablist" aria-label="Filter by status">
          {FILTERS.map((f) => (
            <button
              key={f}
              role="tab"
              aria-selected={filter === f}
              onClick={() => setFilter(f)}
              className="btn btn-sm"
              style={{
                background: filter === f ? "var(--surface-3)" : "transparent",
                color: filter === f ? "var(--text)" : "var(--text-3)",
              }}
            >
              {f === "ALL" ? "All" : f[0] + f.slice(1).toLowerCase()}
              <span className="tab-count">{counts[f]}</span>
            </button>
          ))}
        </div>
        <div className="relative sm:w-64 sm:shrink-0">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-fg-3" />
          <input className="input pl-9" placeholder="Search incidents" value={query}
            onChange={(e) => setQuery(e.target.value)} aria-label="Search incidents" />
        </div>
      </div>

      {loading ? (
        <SkeletonRows rows={5} />
      ) : visible.length === 0 ? (
        <EmptyState
          icon={<Search className="h-6 w-6" />}
          title={incidents.length ? "No incidents match this filter" : "No incidents yet"}
          description={incidents.length
            ? "Try a different status or search term."
            : "Open an incident manually, connect a GitHub webhook, or simulate an outage to see an investigation end to end."}
          action={!incidents.length && <Button variant="primary" onClick={() => setShowCreate(true)}>New incident</Button>}
        />
      ) : (
        <div className="card overflow-hidden">
          {/* Desktop table */}
          <table className="table hidden lg:table">
            <thead>
              <tr>
                <th>Incident</th>
                <th>Severity</th>
                <th>Status</th>
                <th>Confidence</th>
                <th className="text-right">Opened</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((inc) => (
                <tr key={inc.id} className="table-row-link" onClick={() => open(inc)}
                  onKeyDown={(e) => e.key === "Enter" && open(inc)} tabIndex={0}>
                  <td className="max-w-md">
                    <div className="truncate font-medium text-fg">{inc.title}</div>
                    <div className="code mt-0.5 text-fg-3">{inc.service}</div>
                  </td>
                  <td><SeverityBadge severity={inc.severity} /></td>
                  <td><StatusBadge status={inc.status} /></td>
                  <td>
                    {inc.confidence_score != null ? (
                      <span className="code font-medium" style={{ color: confidenceColor(inc.confidence_score) }}>
                        {inc.confidence_score.toFixed(0)}/100
                      </span>
                    ) : <span className="text-fg-3">—</span>}
                  </td>
                  <td className="whitespace-nowrap text-right text-fg-3">{timeAgo(inc.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {/* Mobile list */}
          <ul className="divide-y lg:hidden" style={{ borderColor: "var(--border)" }}>
            {visible.map((inc) => (
              <li key={inc.id} style={{ borderColor: "var(--border)" }}>
                <button className="w-full p-4 text-left table-row-link" onClick={() => open(inc)}>
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge severity={inc.severity} />
                    <StatusBadge status={inc.status} />
                    <span className="ml-auto text-xs text-fg-3">{timeAgo(inc.created_at)}</span>
                  </div>
                  <div className="mt-2 font-medium text-fg">{inc.title}</div>
                  <div className="code mt-1 text-fg-3">{inc.service}</div>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <NewIncidentModal open={showCreate} onClose={() => setShowCreate(false)} onCreated={open} />
    </AppShell>
  );
}
