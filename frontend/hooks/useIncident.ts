/**
 * useIncident — Investigation Data Hook
 * ========================================
 * Fetches and polls all data for an investigation page.
 *
 * - Loads incident + events + hypotheses + evidence + recommendations
 * - Polls every 3 seconds while the investigation is active
 * - Also polls a freshly opened incident (status OPEN for < 2 minutes) because
 *   the background job flips it to INVESTIGATING a moment after creation
 *
 * Usage:
 *   const { data, loading, error, reload } = useIncident(id);
 */

"use client";

import { useState, useEffect, useCallback } from "react";
import { api } from "@/lib/api";
import type { InvestigationData } from "@/types";

const POLL_INTERVAL_MS = 3000;
const STARTUP_GRACE_MS = 2 * 60 * 1000;

export function useIncident(id: string) {
  const [data, setData] = useState<InvestigationData>({
    incident: null,
    events: [],
    hypotheses: [],
    evidence: [],
    recommendations: [],
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [incident, events, hypotheses, evidence, recommendations] = await Promise.all([
        api.getIncident(id),
        api.getEvents(id),
        api.getHypotheses(id),
        api.getEvidence(id),
        api.getRecommendations(id),
      ]);
      setData({ incident, events, hypotheses, evidence, recommendations });
      setError(null);
    } catch (e: any) {
      setError(e.message || "Failed to load investigation data");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  const incident = data.incident;
  const isInvestigating = incident?.status === "INVESTIGATING";
  const justOpened =
    incident?.status === "OPEN" &&
    Date.now() - new Date(incident.created_at).getTime() < STARTUP_GRACE_MS &&
    !data.events.some((e) => e.event_type === "INVESTIGATION_FAILED");
  const shouldPoll = isInvestigating || justOpened;

  useEffect(() => {
    if (!shouldPoll) return;
    const interval = setInterval(load, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [shouldPoll, load]);

  return { data, loading, error, reload: load, isInvestigating, isPolling: shouldPoll };
}
