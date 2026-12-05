"use client";

import { useEffect, useState } from "react";
import { BarChart2, CheckCircle2, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { AppShell } from "@/components/AppShell";
import { confidenceColor } from "@/components/ConfidenceBar";
import { EmptyState, ErrorBanner, PageHeader, SkeletonRows, StatCard } from "@/components/ui";
import type { EvaluationResults } from "@/types";

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

function Pass({ ok }: { ok: boolean }) {
  return ok
    ? <CheckCircle2 className="h-4 w-4" style={{ color: "var(--success)" }} aria-label="Correct" />
    : <XCircle className="h-4 w-4" style={{ color: "var(--danger)" }} aria-label="Incorrect" />;
}

export default function EvaluationPage() {
  const [results, setResults] = useState<EvaluationResults | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getEvaluationResults().then(setResults).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, []);

  const metrics = results && results.status !== "no_results" ? [
    { label: "Top-1 accuracy", value: results.top1_accuracy, target: "≥ 80%", ok: results.top1_accuracy >= 0.8 },
    { label: "Top-3 accuracy", value: results.top3_accuracy, target: "≥ 95%", ok: results.top3_accuracy >= 0.95 },
    { label: "Evidence recall", value: results.avg_evidence_recall, target: "≥ 85%", ok: results.avg_evidence_recall >= 0.85 },
    { label: "Unsupported claims", value: results.unsupported_primary_claim_rate, target: "≤ 5%", ok: results.unsupported_primary_claim_rate <= 0.05 },
  ] : [];

  return (
    <AppShell>
      <PageHeader
        title="Evaluation"
        description="Agent accuracy against held-out ground truth for the incident-lab scenarios."
      />
      {error && <ErrorBanner message={error} />}

      {loading ? <SkeletonRows rows={4} /> : !metrics.length ? (
        <EmptyState
          icon={<BarChart2 className="h-6 w-6" />}
          title="No benchmark results yet"
          description={<>Run the benchmark from the backend directory, then reload: <span className="code">python scripts/run_evaluation.py</span></>}
        />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-2.5 sm:gap-3 md:grid-cols-4">
            {metrics.map((m) => (
              <StatCard key={m.label} label={m.label} value={pct(m.value)} hint={`Target ${m.target}`} tone={m.ok ? "success" : "danger"} />
            ))}
          </div>

          <div className="card table-wrap">
            <table className="table">
              <thead>
                <tr><th>Incident</th><th>Top-1</th><th>Top-3</th><th>Confidence</th><th>Duration</th><th>Expected root cause</th></tr>
              </thead>
              <tbody>
                {(results!.per_incident || []).filter((r) => !r.error).map((r) => (
                  <tr key={r.incident_id}>
                    <td className="code text-fg">{r.incident_id}</td>
                    <td><Pass ok={r.top1_correct} /></td>
                    <td><Pass ok={r.top3_correct} /></td>
                    <td className="code font-medium" style={{ color: confidenceColor(r.confidence_score) }}>{r.confidence_score?.toFixed(0)}/100</td>
                    <td className="code">{r.duration_seconds}s</td>
                    <td className="max-w-xs truncate">{r.expected_root_cause?.replace(/_/g, " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-right text-xs text-fg-3">
            Benchmark run {results!.benchmark_date ? new Date(results!.benchmark_date).toLocaleString() : "—"} ·{" "}
            {results!.incidents_tested} incidents
          </p>
        </div>
      )}
    </AppShell>
  );
}
