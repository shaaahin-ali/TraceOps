/**
 * API client for RootTrace backend.
 * Handles auth headers automatically.
 */

import type {
  Evidence, Incident, InvestigationEvent, Hypothesis, LogClusterResult,
  Recommendation, Repository, SimulationScenario,
} from "@/types";

export interface ApprovalResponse {
  status: string;
  note?: string;
  revert_executed?: boolean;
  revert_success?: boolean | null;
  revert_sha?: string | null;
}

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function getToken(): string {
  if (typeof window === "undefined") return "";
  return localStorage.getItem("rt_token") || "";
}

async function send(path: string, options: RequestInit = {}): Promise<Response> {
  const token = getToken();
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(options.headers || {}),
      },
    });
  } catch {
    throw new Error(`Cannot reach the RootTrace API at ${API_URL}. Is the backend running?`);
  }

  if (res.status === 401) {
    localStorage.removeItem("rt_token");
    window.location.href = "/login";
    throw new Error("Unauthorized");
  }

  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return res;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await send(path, options);
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Fetch an authenticated file and hand it to the browser as a download. */
async function download(path: string, fallbackName: string): Promise<void> {
  const res = await send(path);
  const blob = await res.blob();
  const match = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = match?.[1] || fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  // Incidents
  getIncidents: () => request<Incident[]>("/api/incidents"),
  getIncident: (id: string) => request<Incident>(`/api/incidents/${id}`),
  createIncident: (data: Partial<Incident>) =>
    request<Incident>("/api/incidents", { method: "POST", body: JSON.stringify(data) }),
  startInvestigation: (id: string) => request<{ status: string }>(`/api/incidents/${id}/investigate`, { method: "POST" }),
  getEvents: (id: string) => request<InvestigationEvent[]>(`/api/incidents/${id}/events`),
  getHypotheses: (id: string) => request<Hypothesis[]>(`/api/incidents/${id}/hypotheses`),
  getEvidence: (id: string) => request<Evidence[]>(`/api/incidents/${id}/evidence`),
  getRecommendations: (id: string) => request<Recommendation[]>(`/api/incidents/${id}/recommendations`),
  getLogClusters: (id: string) => request<LogClusterResult>(`/api/incidents/${id}/log-clusters`),
  exportPostmortem: (id: string, format: "markdown" | "html") =>
    download(`/api/incidents/${id}/export?format=${format}`, `postmortem.${format === "html" ? "html" : "md"}`),

  // Chaos simulator
  getScenarios: () => request<SimulationScenario[]>("/api/incidents/simulate/scenarios"),
  simulate: (scenario: string) =>
    request<Incident>("/api/incidents/simulate", { method: "POST", body: JSON.stringify({ scenario }) }),

  // Approvals
  approve: (recId: string, reason?: string) => request<ApprovalResponse>(`/api/recommendations/${recId}/approve`, {
    method: "POST", body: JSON.stringify({ reason: reason || "" })
  }),
  reject: (recId: string, reason?: string) => request<unknown>(`/api/recommendations/${recId}/reject`, {
    method: "POST", body: JSON.stringify({ reason: reason || "" })
  }),

  // Repositories
  getRepositories: () => request<Repository[]>("/api/repositories"),
  addRepository: (data: { service: string; url?: string; local_path?: string }) =>
    request<Repository>("/api/repositories", { method: "POST", body: JSON.stringify(data) }),
  syncRepository: (service: string) =>
    request<Repository>(`/api/repositories/${encodeURIComponent(service)}/sync`, { method: "POST" }),
  removeRepository: (service: string) =>
    request<void>(`/api/repositories/${encodeURIComponent(service)}`, { method: "DELETE" }),

  // Evaluation
  getEvaluationResults: () => request<any>("/api/evaluation/results"),
};
