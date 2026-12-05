"use client";

/**
 * Approvals Page – /approvals
 * ==============================
 * Queue of medium/high-risk recommendations waiting for an SRE decision,
 * across all incidents. Highest risk first.
 *
 * Approving records the decision. The backend only runs a real `git revert`
 * when ENABLE_REAL_REVERT is set; otherwise it is simulated.
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckSquare, GitMerge, RefreshCw, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/hooks/useAuth";
import { AppShell } from "@/components/AppShell";
import { RiskBadge, SeverityBadge } from "@/components/Badge";
import { Button, EmptyState, ErrorBanner, Modal, PageHeader, SkeletonRows } from "@/components/ui";
import type { Incident, Recommendation } from "@/types";

interface PendingItem {
  recommendation: Recommendation;
  incident: Incident;
}

interface RevertResult {
  success: boolean;
  message: string;
  sha?: string | null;
  revert_executed?: boolean;
}

const RISK_ORDER: Record<string, number> = { HIGH: 0, MEDIUM: 1, LOW: 2 };

export default function ApprovalsPage() {
  const { hasRole, user } = useAuth();
  const [items, setItems] = useState<PendingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [modal, setModal] = useState<{ item: PendingItem; action: "approve" | "reject" } | null>(null);
  const [reason, setReason] = useState("");
  const [acting, setActing] = useState(false);
  // Result banner after approval
  const [revertResult, setRevertResult] = useState<RevertResult | null>(null);

  const load = useCallback(async () => {
    try {
      const incidents = await api.getIncidents();
      const lists = await Promise.all(
        incidents.map(async (incident) =>
          (await api.getRecommendations(incident.id))
            .filter((r) => r.status === "PENDING" && r.risk_level !== "LOW")
            .map((recommendation) => ({ recommendation, incident })),
        ),
      );
      setItems(lists.flat().sort((a, b) =>
        (RISK_ORDER[a.recommendation.risk_level] ?? 9) - (RISK_ORDER[b.recommendation.risk_level] ?? 9)));
      setError("");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function decide() {
    if (!modal) return;
    setActing(true);
    try {
      const id = modal.item.recommendation.id;
      if (modal.action === "reject") {
        await api.reject(id, reason);
      } else {
        const result = await api.approve(id, reason);
        // Show revert result if the backend ran one
        setRevertResult({
          success: result.revert_success ?? true,
          message: result.note ?? (result.revert_executed
            ? `Revert run for commit ${result.revert_sha ?? ""}`
            : "Approval recorded."),
          sha: result.revert_sha,
          revert_executed: result.revert_executed,
        });
      }

      setModal(null);
      setReason("");
      await load();
    } catch (e: any) {
      setError(e.message);
      setModal(null);
    } finally {
      setActing(false);
    }
  }

  const canDecide = hasRole("SRE", "ADMIN");

  return (
    <AppShell>
      <PageHeader
        title="Approvals"
        description="Remediations the agent will not run on its own. Review the evidence, then approve or reject."
        actions={
          <Button icon={<RefreshCw className="h-4 w-4" />} loading={refreshing}
            onClick={() => { setRefreshing(true); load(); }}>
            Refresh
          </Button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={load} />}

      {user && !canDecide && (
        <div className="card mb-4 p-3 text-sm text-fg-2">
          You are signed in as {user.role}. Only SRE and Admin users can approve or reject remediations.
        </div>
      )}

      {/* Revert result banner */}
      {revertResult && (
        <div
          className={`card mb-4 flex items-start gap-3 p-4 ${
            revertResult.success ? "tint-success" : "tint-warning"
          }`}
        >
          {revertResult.success ? (
            <GitMerge className="mt-0.5 h-5 w-5 shrink-0 text-success" />
          ) : (
            <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-warning" />
          )}
          <div className="flex-1 text-sm">
            <div className="font-semibold text-fg">
              {revertResult.revert_executed ? "Git revert run" : "Approval recorded"}
            </div>
            <div className="mt-0.5 text-fg-2">{revertResult.message}</div>
            {revertResult.sha && (
              <div className="mt-1 font-mono text-xs text-fg-3">SHA: {revertResult.sha}</div>
            )}
          </div>
          <button
            onClick={() => setRevertResult(null)}
            className="text-fg-3 hover:text-fg"
            aria-label="Dismiss"
          >
            ×
          </button>
        </div>
      )}

      {loading ? (
        <SkeletonRows rows={3} />
      ) : items.length === 0 ? (
        <EmptyState icon={<CheckSquare className="h-6 w-6" />} title="Nothing waiting for approval"
          description="Medium and high-risk recommendations from investigations will appear here." />
      ) : (
        <div className="space-y-3">
          {items.map((item) => {
            const r = item.recommendation;
            const hasGitRevert = r.rollback_strategy?.includes("git revert");
            return (
              <div key={r.id} className="card p-4 sm:p-5">
                <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
                  <div className="min-w-0 flex-1">
                    <div className="mb-2 flex flex-wrap items-center gap-2">
                      <RiskBadge level={r.risk_level} />
                      <SeverityBadge severity={item.incident.severity} />
                      {hasGitRevert && (
                        <span className="inline-flex items-center gap-1 rounded-full tint-accent px-2 py-0.5 text-xs font-medium text-accent">
                          <GitMerge className="h-3 w-3" /> Includes a git revert
                        </span>
                      )}
                      <Link href={`/investigation/${item.incident.id}`} className="inline-flex min-h-[32px] w-full items-center text-xs text-fg-3 underline-offset-2 hover:text-fg hover:underline sm:w-auto">
                        {item.incident.title}
                      </Link>
                    </div>
                    <h3 className="text-base font-medium text-fg">{r.action}</h3>
                    <p className="mt-1 text-sm text-fg-2">{r.reason}</p>
                    <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
                      {[["Expected outcome", r.expected_outcome], ["Impact", r.potential_impact], ["Rollback", r.rollback_strategy]]
                        .filter(([, v]) => v)
                        .map(([k, v]) => (
                          <div key={k}><dt className="text-xs text-fg-3">{k}</dt><dd className="mt-0.5 text-fg-2">{v}</dd></div>
                        ))}
                    </dl>
                    {hasGitRevert && canDecide && (
                      <p className="mt-2 text-xs text-accent">
                        The revert is simulated unless real reverts are enabled on the server.
                      </p>
                    )}
                  </div>
                  {canDecide && (
                    <div className="flex shrink-0 gap-2 border-t pt-4 lg:border-0 lg:pt-0" style={{ borderColor: "var(--border)" }}>
                      <Button variant="success" className="flex-1 lg:flex-none" onClick={() => setModal({ item, action: "approve" })}>Approve</Button>
                      <Button variant="danger" className="flex-1 lg:flex-none" onClick={() => setModal({ item, action: "reject" })}>Reject</Button>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <Modal
        open={!!modal}
        onClose={() => !acting && setModal(null)}
        title={modal?.action === "approve" ? "Approve remediation" : "Reject remediation"}
        footer={
          <>
            <Button variant="ghost" onClick={() => setModal(null)} disabled={acting}>Cancel</Button>
            <Button variant={modal?.action === "approve" ? "primary" : "danger"} loading={acting} onClick={decide}>
              {modal?.action === "approve" ? "Approve" : "Reject"}
            </Button>
          </>
        }
      >
        <p className="mb-2 text-sm font-medium text-fg">{modal?.item.recommendation.action}</p>
        {modal?.action === "approve" && modal?.item.recommendation.rollback_strategy?.includes("git revert") && (
          <div className="mb-4 rounded-md border tint-accent p-3 text-xs text-accent">
            <div className="font-semibold">Git revert</div>
            <div className="mt-0.5 text-accent">
              Approving records your decision. The repository changes only if real reverts are enabled on the server.
            </div>
          </div>
        )}
        <label className="label" htmlFor="reason">Reason (recorded in the audit trail)</label>
        <textarea id="reason" className="input" rows={3} value={reason} onChange={(e) => setReason(e.target.value)}
          placeholder={modal?.action === "approve" ? "Verified the diff; rollback plan is safe." : "Why this should not run."} />
      </Modal>
    </AppShell>
  );
}
