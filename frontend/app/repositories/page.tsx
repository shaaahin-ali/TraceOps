"use client";

/**
 * Repositories Page — /repositories
 * ===================================
 * Which Git repository backs each service, plus GitHub webhook setup.
 * Investigations read commits and diffs from the repository tracked for the
 * incident's service.
 */

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, GitBranch, Plus, RefreshCw, Trash2 } from "lucide-react";
import { api, API_URL } from "@/lib/api";
import { useAuth } from "@/hooks/useAuth";
import { AppShell } from "@/components/AppShell";
import { Button, EmptyState, ErrorBanner, Modal, PageHeader, SkeletonRows, timeAgo } from "@/components/ui";
import type { Repository } from "@/types";

function CopyField({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-center gap-2">
      <code className="code-block min-w-0 flex-1 py-2">{value}</code>
      <Button size="sm" variant="ghost" aria-label="Copy" onClick={() => {
        navigator.clipboard?.writeText(value).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); });
      }}>
        {copied ? <Check className="h-4 w-4" style={{ color: "var(--success)" }} /> : <Copy className="h-4 w-4" />}
      </Button>
    </div>
  );
}

export default function RepositoriesPage() {
  const { hasRole } = useAuth();
  const [repos, setRepos] = useState<Repository[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({ service: "", source: "url" as "url" | "local", value: "" });
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState("");

  const canManage = hasRole("SRE", "ADMIN");

  const load = useCallback(async () => {
    try {
      setRepos(await api.getRepositories());
      setError("");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function act(service: string, fn: () => Promise<unknown>) {
    setBusy(service);
    try {
      await fn();
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setAdding(true);
    setAddError("");
    try {
      await api.addRepository({
        service: form.service.trim(),
        ...(form.source === "url" ? { url: form.value.trim() } : { local_path: form.value.trim() }),
      });
      setShowAdd(false);
      setForm({ service: "", source: "url", value: "" });
      await load();
    } catch (err: any) {
      setAddError(err.message);
    } finally {
      setAdding(false);
    }
  }

  const webhookUrl = `${API_URL}/api/webhooks/github`;

  return (
    <AppShell>
      <PageHeader
        title="Repositories"
        description="Link each service to its Git repository so investigations can read the exact commits and diffs that shipped."
        actions={canManage && (
          <Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setShowAdd(true)}>Track repository</Button>
        )}
      />

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading ? <SkeletonRows rows={2} /> : repos.length === 0 ? (
        <EmptyState icon={<GitBranch className="h-6 w-6" />} title="No repositories tracked"
          description="Track a repository, or connect the GitHub webhook below and repositories are added on the first event." />
      ) : (
        <>
        {/* Phones and tablets: one card per repository, with the same actions */}
        <ul className="space-y-3 lg:hidden">
          {repos.map((r) => (
            <li key={r.service} className="card p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="code font-medium text-fg">{r.service}</span>
                <span className={`badge ${r.healthy ? "badge-success" : "badge-danger"}`}>
                  {r.healthy ? (r.source === "builtin" ? "Built-in lab" : r.source === "local" ? "Local" : "Mirrored") : "Error"}
                </span>
                <span className="ml-auto text-xs text-fg-3">
                  {r.source === "builtin" ? "" : `Synced ${timeAgo(r.last_synced)}`}
                </span>
              </div>
              <div className="mt-2 break-all text-sm text-fg-2">{r.full_name ?? r.url ?? r.path}</div>
              {r.commit_count != null && <div className="mt-0.5 text-xs text-fg-3">{r.commit_count.toLocaleString()} commits</div>}
              {r.error && <div className="mt-1 break-words text-xs" style={{ color: "var(--danger)" }}>{r.error}</div>}
              {r.head_sha && (
                <div className="mt-3 border-t pt-3" style={{ borderColor: "var(--border)" }}>
                  <div className="text-xs text-fg-3">Latest commit · {timeAgo(r.head_time)}</div>
                  <div className="mt-0.5 text-sm text-fg-2"><span className="code text-fg-3">{r.head_sha}</span> {r.head_message}</div>
                </div>
              )}
              {canManage && r.source !== "builtin" && (
                <div className="mt-3 flex gap-2">
                  <Button size="sm" className="flex-1" loading={busy === r.service}
                    onClick={() => act(r.service, () => api.syncRepository(r.service))}
                    icon={<RefreshCw className="h-4 w-4" />}>Sync</Button>
                  <Button size="sm" variant="danger" className="flex-1" disabled={busy === r.service}
                    onClick={() => confirm(`Stop tracking ${r.service}?`) && act(r.service, () => api.removeRepository(r.service))}
                    icon={<Trash2 className="h-4 w-4" />}>Stop tracking</Button>
                </div>
              )}
            </li>
          ))}
        </ul>

        <div className="card table-wrap hidden lg:block">
          <table className="table">
            <thead>
              <tr><th>Service</th><th>Repository</th><th>Latest commit</th><th>Synced</th><th className="text-right">Actions</th></tr>
            </thead>
            <tbody>
              {repos.map((r) => (
                <tr key={r.service}>
                  <td>
                    <div className="code whitespace-nowrap font-medium text-fg">{r.service}</div>
                    <div className="mt-1">
                      <span className={`badge ${r.healthy ? "badge-success" : "badge-danger"}`}>
                        {r.healthy ? (r.source === "builtin" ? "Built-in lab" : r.source === "local" ? "Local" : "Mirrored") : "Error"}
                      </span>
                    </div>
                  </td>
                  <td className="max-w-xs">
                    <div className="truncate text-fg-2" title={r.url ?? r.path}>{r.full_name ?? r.url ?? r.path}</div>
                    {r.commit_count != null && <div className="text-xs text-fg-3">{r.commit_count.toLocaleString()} commits</div>}
                    {r.error && <div className="text-xs" style={{ color: "var(--danger)" }}>{r.error}</div>}
                  </td>
                  <td className="max-w-xs">
                    {r.head_sha ? (
                      <>
                        <div className="truncate text-fg-2" title={r.head_message}><span className="code text-fg-3">{r.head_sha}</span> {r.head_message}</div>
                        <div className="text-xs text-fg-3">{timeAgo(r.head_time)}</div>
                      </>
                    ) : "—"}
                  </td>
                  <td className="whitespace-nowrap text-fg-3">{r.source === "builtin" ? "—" : timeAgo(r.last_synced)}</td>
                  <td className="text-right">
                    {canManage && r.source !== "builtin" && (
                      <div className="inline-flex gap-1">
                        <Button size="sm" variant="ghost" aria-label={`Sync ${r.service}`} title="Fetch latest commits"
                          loading={busy === r.service} onClick={() => act(r.service, () => api.syncRepository(r.service))}
                          icon={<RefreshCw className="h-4 w-4" />} />
                        <Button size="sm" variant="ghost" aria-label={`Stop tracking ${r.service}`} title="Stop tracking"
                          disabled={busy === r.service}
                          onClick={() => confirm(`Stop tracking ${r.service}?`) && act(r.service, () => api.removeRepository(r.service))}
                          icon={<Trash2 className="h-4 w-4" />} />
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </>
      )}

      {/* Webhook setup */}
      <section className="mt-10">
        <h2 className="text-lg font-semibold text-fg">Automatic incidents from GitHub</h2>
        <p className="mt-1 max-w-2xl text-sm text-fg-2">
          Add a webhook to any repository. Failed GitHub Actions runs and failed deployments open an incident and start an
          investigation automatically. Pushes keep the mirrored repository current.
        </p>
        <ol className="mt-5 grid gap-3 sm:gap-4 lg:grid-cols-3">
          <li className="card p-5">
            <div className="section-label">Step 1</div>
            <div className="mt-2 text-sm font-medium text-fg">Payload URL</div>
            <p className="mb-3 mt-1 text-xs text-fg-3">GitHub must be able to reach this address. For local testing, expose the backend port with a tunnel.</p>
            <CopyField value={webhookUrl} />
          </li>
          <li className="card p-5">
            <div className="section-label">Step 2</div>
            <div className="mt-2 text-sm font-medium text-fg">Content type and secret</div>
            <p className="mt-1 text-xs text-fg-3">
              Choose <span className="code">application/json</span>. Use the same random secret in GitHub and in the backend
              <span className="code"> GITHUB_WEBHOOK_SECRET</span>. Without it, production rejects every delivery.
            </p>
          </li>
          <li className="card p-5">
            <div className="section-label">Step 3</div>
            <div className="mt-2 text-sm font-medium text-fg">Events</div>
            <p className="mt-1 text-xs text-fg-3">Select individual events:</p>
            <ul className="mt-2 space-y-1 text-sm text-fg-2">
              <li><span className="code">push</span> keeps history current</li>
              <li><span className="code">workflow_run</span> failed CI/CD opens an incident</li>
              <li><span className="code">deployment_status</span> failed deploy opens an incident</li>
            </ul>
          </li>
        </ol>
        <p className="mt-4 text-xs text-fg-3">
          Private repositories: set <span className="code">GITHUB_TOKEN</span> (read-only contents scope) in the backend. It is
          sent per request and never written to disk.
        </p>
      </section>

      <Modal
        open={showAdd}
        onClose={() => !adding && setShowAdd(false)}
        title="Track a repository"
        width={520}
        footer={
          <>
            <Button variant="ghost" onClick={() => setShowAdd(false)} disabled={adding}>Cancel</Button>
            <Button variant="primary" type="submit" form="add-repo" loading={adding}>
              {adding && form.source === "url" ? "Cloning…" : "Track repository"}
            </Button>
          </>
        }
      >
        {addError && <ErrorBanner message={addError} />}
        <form id="add-repo" onSubmit={add} className="space-y-4">
          <div>
            <label className="label" htmlFor="r-service">Service name</label>
            <input id="r-service" className="input code" required value={form.service} placeholder="payment-api"
              pattern="[a-z0-9][a-z0-9._\-]*" title="Lowercase letters, digits, '.', '_' or '-'"
              onChange={(e) => setForm((f) => ({ ...f, service: e.target.value }))} />
            <p className="mt-1 text-xs text-fg-3">Must match the service name used on incidents.</p>
          </div>
          <div>
            <span className="label">Source</span>
            <div className="flex gap-2">
              {(["url", "local"] as const).map((s) => (
                <button type="button" key={s} onClick={() => setForm((f) => ({ ...f, source: s, value: "" }))}
                  className="btn btn-sm" aria-pressed={form.source === s}
                  style={{ background: form.source === s ? "var(--surface-3)" : "transparent", color: form.source === s ? "var(--text)" : "var(--text-3)" }}>
                  {s === "url" ? "HTTPS URL" : "Local path"}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="label" htmlFor="r-value">{form.source === "url" ? "Repository URL" : "Path on the backend host"}</label>
            <input id="r-value" className="input code" required value={form.value}
              placeholder={form.source === "url" ? "https://github.com/acme/payment-api.git" : "C:\\code\\payment-api"}
              onChange={(e) => setForm((f) => ({ ...f, value: e.target.value }))} />
            {form.source === "url" && <p className="mt-1 text-xs text-fg-3">The repository is mirror-cloned on the backend. Large repositories take a while.</p>}
          </div>
        </form>
      </Modal>
    </AppShell>
  );
}
