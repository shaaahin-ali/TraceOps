"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft, ChevronDown, Download, FileCode2, FileText, Play, RefreshCw, Target,
} from "lucide-react";
import { api } from "@/lib/api";
import { useIncident } from "@/hooks/useIncident";
import { AppShell } from "@/components/AppShell";
import {
  HypothesisBadge, LevelBadge, RecStatusBadge, RiskBadge, SeverityBadge, SourceBadge, StatusBadge,
} from "@/components/Badge";
import { ConfidenceBar } from "@/components/ConfidenceBar";
import { Timeline } from "@/components/Timeline";
import { Button, EmptyState, ErrorBanner, Skeleton, SkeletonRows, timeAgo } from "@/components/ui";
import type { Evidence, Hypothesis, LogClusterResult, Recommendation } from "@/types";

type Tab = "overview" | "timeline" | "hypotheses" | "evidence" | "logs" | "actions" | "report";

// ── Export menu ───────────────────────────────────────────────

function ExportMenu({ incidentId }: { incidentId: string }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  async function run(format: "markdown" | "html") {
    setBusy(format);
    setError("");
    try {
      await api.exportPostmortem(incidentId, format);
      setOpen(false);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  const items = [
    { format: "html" as const, icon: FileText, title: "HTML report", text: "Styled page for email, or print to PDF" },
    { format: "markdown" as const, icon: FileCode2, title: "Markdown", text: "For wikis, Confluence or a PR" },
  ];

  return (
    <div className="relative" ref={ref}>
      <Button icon={<Download className="h-4 w-4" />} onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}>
        Export postmortem <ChevronDown className="h-3.5 w-3.5 text-fg-3" />
      </Button>
      {open && (
        <div role="menu" className="card animate-fade-up absolute right-0 z-40 mt-2 w-[min(18rem,calc(100vw-2rem))] p-1.5" style={{ boxShadow: "var(--shadow)" }}>
          {items.map(({ format, icon: Icon, title, text }) => (
            <button key={format} role="menuitem" disabled={!!busy} onClick={() => run(format)}
              className="flex w-full items-start gap-3 rounded-sm px-2.5 py-2 text-left transition-colors hover:bg-surface-3 disabled:opacity-60">
              <Icon className="mt-0.5 h-4 w-4 text-fg-3" />
              <div className="flex-1">
                <div className="flex items-center gap-2 text-sm font-medium text-fg">
                  {title} {busy === format && <span className="spinner" style={{ color: "var(--accent)" }} />}
                </div>
                <div className="text-xs text-fg-2">{text}</div>
              </div>
            </button>
          ))}
          {error && <div className="px-2.5 py-2 text-xs" style={{ color: "var(--danger)" }}>{error}</div>}
        </div>
      )}
    </div>
  );
}

// ── Sections ──────────────────────────────────────────────────

function HypothesisCard({ h, primary }: { h: Hypothesis; primary?: boolean }) {
  return (
    <div className="card p-5" style={primary ? { borderColor: "rgba(255,255,255,0.45)" } : undefined}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="code font-medium text-fg-2">{h.hypothesis_id}</span>
        {primary && <span className="badge badge-accent">Most likely</span>}
        <span className="ml-auto"><HypothesisBadge status={h.status} /></span>
      </div>
      <p className="text-base font-medium text-fg">{h.description}</p>
      {h.confidence_score != null && <div className="mt-4"><ConfidenceBar score={h.confidence_score} /></div>}
      {!!h.missing_evidence?.length && (
        <p className="mt-3 text-xs text-fg-3">Missing evidence: {h.missing_evidence.join(", ")}</p>
      )}
    </div>
  );
}

function EvidenceItem({ ev }: { ev: Evidence }) {
  const [expanded, setExpanded] = useState(false);
  const long = ev.content.length > 360;
  return (
    <div className="card p-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <SourceBadge source={ev.source_type} />
        {ev.source_id && <span className="code truncate text-fg-3">{ev.source_id}</span>}
        {!!ev.supports?.length && <span className="text-xs" style={{ color: "var(--success)" }}>supports {ev.supports.join(", ")}</span>}
        {!!ev.contradicts?.length && <span className="text-xs" style={{ color: "var(--danger)" }}>contradicts {ev.contradicts.join(", ")}</span>}
        {ev.relevance_score != null && (
          <span className="code ml-auto text-fg-3">{(ev.relevance_score * 100).toFixed(0)}% relevant</span>
        )}
      </div>
      <pre className="code-block">{expanded || !long ? ev.content : `${ev.content.slice(0, 360)}…`}</pre>
      {long && (
        <button className="btn btn-ghost btn-sm mt-2 px-0 text-xs font-medium" style={{ color: "var(--accent)" }} onClick={() => setExpanded((x) => !x)}>
          {expanded ? "Show less" : "Show full evidence"}
        </button>
      )}
    </div>
  );
}

function RecommendationCard({ rec, onDecide, busy }: {
  rec: Recommendation; onDecide: (id: string, approve: boolean) => void; busy: boolean;
}) {
  const needsApproval = rec.status === "PENDING" && rec.risk_level !== "LOW";
  return (
    <div className="card p-5">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <RiskBadge level={rec.risk_level} />
        <span className="ml-auto"><RecStatusBadge status={rec.status} /></span>
      </div>
      <h3 className="text-base font-medium text-fg">{rec.action}</h3>
      <p className="mt-1 text-sm text-fg-2">{rec.reason}</p>
      <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-3">
        {[["Expected outcome", rec.expected_outcome], ["Impact", rec.potential_impact], ["Rollback", rec.rollback_strategy]]
          .filter(([, v]) => v)
          .map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs text-fg-3">{k}</dt>
              <dd className="mt-0.5 text-fg-2">{v}</dd>
            </div>
          ))}
      </dl>
      {needsApproval && (
        <div className="mt-4 flex flex-col gap-2 border-t pt-4 sm:flex-row sm:items-center" style={{ borderColor: "var(--border)" }}>
          <Button variant="success" size="sm" loading={busy} onClick={() => onDecide(rec.id, true)}>Approve</Button>
          <Button variant="danger" size="sm" disabled={busy} onClick={() => onDecide(rec.id, false)}>Reject</Button>
          <span className="ml-auto self-center text-xs text-fg-3">Requires SRE sign-off</span>
        </div>
      )}
    </div>
  );
}

function LogPatterns({ id }: { id: string }) {
  const [data, setData] = useState<LogClusterResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getLogClusters(id).then(setData).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <ErrorBanner message={error} />;
  if (!data) return <SkeletonRows rows={5} />;
  if (!data.clusters.length) {
    return <EmptyState title="No logs in the incident window" description="Log patterns appear once log lines exist for this service around the incident time." />;
  }

  const max = Math.max(...data.clusters.map((c) => c.count));
  return (
    <div className="space-y-4">
      <p className="text-sm text-fg-2">
        <span className="font-medium text-fg">{data.total_lines.toLocaleString()}</span> log lines grouped into{" "}
        <span className="font-medium text-fg">{data.cluster_count}</span> patterns
        {data.compression_ratio > 1 && <> ({data.compression_ratio}× less to read)</>}. Variable values are shown as{" "}
        <span className="code">&lt;NUM&gt;</span>, <span className="code">&lt;IP&gt;</span>, <span className="code">&lt;*&gt;</span>.
      </p>
      <div className="card overflow-x-auto">
        <table className="table">
          <thead>
            <tr><th>Level</th><th>Count</th><th>Pattern</th><th className="hidden lg:table-cell">Seen</th></tr>
          </thead>
          <tbody>
            {data.clusters.map((c) => (
              <tr key={c.cluster_id}>
                <td><LevelBadge level={c.level} /></td>
                <td className="w-32">
                  <div className="code font-medium text-fg tabular-nums">{c.count.toLocaleString()}</div>
                  <div className="mt-1 h-1 rounded-full" style={{ background: "var(--surface-3)" }}>
                    <div className="h-1 rounded-full" style={{
                      width: `${(c.count / max) * 100}%`,
                      background: c.level === "ERROR" ? "var(--danger)" : c.level === "WARN" ? "var(--warning)" : "var(--text-3)",
                    }} />
                  </div>
                </td>
                <td className="min-w-[280px]">
                  <div className="code text-fg" style={{ wordBreak: "break-word" }}>{c.template}</div>
                  <div className="code mt-1 truncate text-fg-3" title={c.sample}>e.g. {c.sample}</div>
                </td>
                <td className="hidden whitespace-nowrap text-xs text-fg-3 lg:table-cell">
                  {c.first_seen ? new Date(c.first_seen).toLocaleTimeString() : "—"} – {c.last_seen ? new Date(c.last_seen).toLocaleTimeString() : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────

export default function InvestigationPage() {
  const { id } = useParams<{ id: string }>();
  const { data, loading, error, reload, isInvestigating } = useIncident(id);
  const { incident, events, hypotheses, evidence, recommendations } = data;
  const [tab, setTab] = useState<Tab>("overview");
  const [deciding, setDeciding] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");
  const [starting, setStarting] = useState(false);
  const [sourceFilter, setSourceFilter] = useState("ALL");

  const ranked = useMemo(
    () => [...hypotheses].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)),
    [hypotheses],
  );
  const primary = ranked[0];
  const primaryEvidence = primary
    ? evidence.filter((e) => e.supports?.includes(primary.hypothesis_id)).slice(0, 3)
    : [];
  const sources = useMemo(() => Array.from(new Set(evidence.map((e) => e.source_type))), [evidence]);
  const pendingApprovals = recommendations.filter((r) => r.status === "PENDING" && r.risk_level !== "LOW").length;
  const failed = events.some((e) => e.event_type === "INVESTIGATION_FAILED");

  async function decide(recId: string, approve: boolean) {
    setDeciding(recId);
    setActionError("");
    try {
      await (approve ? api.approve(recId) : api.reject(recId));
      await reload();
    } catch (e: any) {
      setActionError(e.message);
    } finally {
      setDeciding(null);
    }
  }

  async function rerun() {
    setStarting(true);
    setActionError("");
    try {
      await api.startInvestigation(id);
      await reload();
    } catch (e: any) {
      setActionError(e.message);
    } finally {
      setStarting(false);
    }
  }

  const TABS: { id: Tab; label: string; count?: number }[] = [
    { id: "overview", label: "Overview" },
    { id: "timeline", label: "Timeline", count: events.length },
    { id: "hypotheses", label: "Hypotheses", count: hypotheses.length },
    { id: "evidence", label: "Evidence", count: evidence.length },
    { id: "logs", label: "Log patterns" },
    { id: "actions", label: "Actions", count: recommendations.length },
    { id: "report", label: "Report" },
  ];

  if (loading) {
    return (
      <AppShell>
        <Skeleton className="mb-4 h-4 w-24" />
        <Skeleton className="mb-3 h-7 w-2/3" />
        <Skeleton className="mb-8 h-5 w-64" />
        <div className="mb-6 grid gap-3 md:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-24" />)}</div>
        <SkeletonRows rows={4} />
      </AppShell>
    );
  }

  if (!incident) {
    return (
      <AppShell>
        <EmptyState title="Incident not found" description={error ?? undefined}
          action={<Link href="/dashboard" className="btn btn-secondary">Back to incidents</Link>} />
      </AppShell>
    );
  }

  return (
    <AppShell>
      <Link href="/dashboard" className="-ml-2 mb-2 inline-flex min-h-[40px] items-center gap-1 rounded-full px-2 gap-1.5 text-sm text-fg-3 hover:text-fg">
        <ArrowLeft className="h-4 w-4" /> Incidents
      </Link>

      {/* Header */}
      <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <SeverityBadge severity={incident.severity} />
            <StatusBadge status={incident.status} />
            <span className="code text-fg-3">{incident.service}</span>
            <span className="text-xs text-fg-3">· opened {timeAgo(incident.created_at)}</span>
          </div>
          <h1 className="text-xl font-semibold text-fg">{incident.title}</h1>
          <p className="mt-2 max-w-3xl whitespace-pre-line text-sm text-fg-2">{incident.description}</p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          {incident.status === "OPEN" && !isInvestigating && (
            <Button icon={<Play className="h-4 w-4" />} loading={starting} onClick={rerun}>
              {failed ? "Retry investigation" : "Investigate"}
            </Button>
          )}
          <Button variant="ghost" icon={<RefreshCw className="h-4 w-4" />} onClick={reload} aria-label="Refresh" />
          <ExportMenu incidentId={incident.id} />
        </div>
      </div>

      {(error || actionError) && <ErrorBanner message={actionError || error || ""} />}

      {/* Summary */}
      <div className="mb-6 grid grid-cols-2 gap-2.5 sm:gap-3 md:grid-cols-3">
        <div className="card col-span-2 p-4 md:col-span-1">
          <div className="text-xs font-medium text-fg-3">Root-cause confidence</div>
          <div className="mt-3">
            {incident.confidence_score != null
              ? <ConfidenceBar score={incident.confidence_score} />
              : <span className="text-sm text-fg-3">{isInvestigating ? "Calculating…" : "Not available yet"}</span>}
          </div>
        </div>
        <div className="card p-4">
          <div className="text-xs font-medium text-fg-3">Evidence collected</div>
          <div className="mt-2 text-2xl font-semibold tabular-nums text-fg">{evidence.length}</div>
          <div className="text-xs text-fg-3">{sources.length} source types</div>
        </div>
        <div className="card p-4">
          <div className="text-xs font-medium text-fg-3">Awaiting approval</div>
          <div className="mt-2 text-2xl font-semibold tabular-nums" style={{ color: pendingApprovals ? "var(--warning)" : undefined }}>
            {pendingApprovals}
          </div>
          <div className="text-xs text-fg-3">{recommendations.length} recommendation{recommendations.length === 1 ? "" : "s"}</div>
        </div>
      </div>

      {/* Tabs */}
      <div className="scroll-x -mx-4 mb-6 gap-6 border-b px-4 sm:mx-0 sm:px-0" style={{ borderColor: "var(--border)" }} role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} className="tab" onClick={() => setTab(t.id)}>
            {t.label}
            {t.count !== undefined && <span className="tab-count">{t.count}</span>}
          </button>
        ))}
      </div>

      <div className="animate-fade-up" key={tab}>
        {tab === "overview" && (
          <div className="grid gap-6 lg:grid-cols-5">
            <div className="space-y-4 lg:col-span-3">
              <div className="section-label flex items-center gap-2"><Target className="h-3.5 w-3.5" /> Primary root cause</div>
              {primary ? (
                <>
                  <HypothesisCard h={primary} primary />
                  {primaryEvidence.length > 0 && (
                    <div className="space-y-3">
                      <div className="section-label">Key evidence</div>
                      {primaryEvidence.map((ev) => <EvidenceItem key={ev.id} ev={ev} />)}
                    </div>
                  )}
                </>
              ) : (
                <EmptyState
                  title={isInvestigating ? "Investigation in progress" : failed ? "Investigation failed" : "No root cause yet"}
                  description={isInvestigating
                    ? "The agent is gathering deployments, diffs, logs and metrics. Results appear here automatically."
                    : failed ? "See the timeline for the error, fix it, then retry." : "Start an investigation to rank root causes."}
                />
              )}
            </div>
            <div className="space-y-4 lg:col-span-2">
              <div className="section-label">Latest activity</div>
              <div className="card p-4">
                <Timeline events={events.slice(-5)} isInvestigating={isInvestigating} />
                {events.length > 5 && (
                  <button className="btn btn-ghost btn-sm mt-1 px-0 text-xs font-medium" style={{ color: "var(--accent)" }} onClick={() => setTab("timeline")}>
                    View all {events.length} events
                  </button>
                )}
              </div>
              {recommendations[0] && (
                <>
                  <div className="section-label">Recommended action</div>
                  <RecommendationCard rec={recommendations[0]} onDecide={decide} busy={deciding === recommendations[0].id} />
                </>
              )}
            </div>
          </div>
        )}

        {tab === "timeline" && (
          <div className="card max-w-3xl p-5"><Timeline events={events} isInvestigating={isInvestigating} /></div>
        )}

        {tab === "hypotheses" && (
          ranked.length
            ? <div className="grid gap-3 lg:grid-cols-2">{ranked.map((h, i) => <HypothesisCard key={h.id} h={h} primary={i === 0} />)}</div>
            : <EmptyState title="No hypotheses yet" description="Hypotheses are generated after evidence collection." />
        )}

        {tab === "evidence" && (
          <div>
            {sources.length > 1 && (
              <div className="scroll-x -mx-4 mb-4 gap-1 px-4 sm:mx-0 sm:flex-wrap sm:px-0">
                {["ALL", ...sources].map((s) => (
                  <button key={s} onClick={() => setSourceFilter(s)} className="btn btn-sm"
                    style={{ background: sourceFilter === s ? "var(--surface-3)" : "transparent", color: sourceFilter === s ? "var(--text)" : "var(--text-3)" }}>
                    {s === "ALL" ? "All sources" : s.replace(/_/g, " ").toLowerCase()}
                  </button>
                ))}
              </div>
            )}
            {evidence.length ? (
              <div className="space-y-3">
                {evidence.filter((e) => sourceFilter === "ALL" || e.source_type === sourceFilter)
                  .map((ev) => <EvidenceItem key={ev.id} ev={ev} />)}
              </div>
            ) : <EmptyState title="No evidence yet" description="Evidence appears as the agent queries each data source." />}
          </div>
        )}

        {tab === "logs" && <LogPatterns id={incident.id} />}

        {tab === "actions" && (
          recommendations.length
            ? <div className="grid gap-3 lg:grid-cols-2">{recommendations.map((r) => (
                <RecommendationCard key={r.id} rec={r} onDecide={decide} busy={deciding === r.id} />))}</div>
            : <EmptyState title="No recommendations yet" description="Remediation steps are proposed after the root cause is ranked." />
        )}

        {tab === "report" && (
          incident.final_report
            ? <article className="card max-w-3xl p-6"><div className="whitespace-pre-wrap text-sm leading-relaxed text-fg-2">{incident.final_report}</div></article>
            : <EmptyState title="Report not generated yet"
                description="The full narrative report is written when the investigation completes. You can export a postmortem at any time." />
        )}
      </div>
    </AppShell>
  );
}
