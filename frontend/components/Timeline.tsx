"use client";

/**
 * Timeline Component
 * ====================
 * Ordered investigation events with a live "agent working" row while active.
 */

import {
  Clock, CheckCircle2, AlertTriangle, Database, FileText, BarChart2, Search, Shield, Zap,
} from "lucide-react";
import type { InvestigationEvent, InvestigationEventType } from "@/types";

const EVENT_ICONS: Partial<Record<InvestigationEventType, React.ElementType>> = {
  INCIDENT_RECEIVED: Zap,
  INCIDENT_CLASSIFIED: Search,
  PLAN_CREATED: FileText,
  TOOL_CALLED: Database,
  TOOL_RESULT: CheckCircle2,
  EVIDENCE_FOUND: Search,
  HYPOTHESES_GENERATED: BarChart2,
  HYPOTHESIS_TESTED: BarChart2,
  VALIDATION_COMPLETED: CheckCircle2,
  ROOT_CAUSE_RANKED: BarChart2,
  RECOMMENDATION_GENERATED: Shield,
  HUMAN_APPROVAL_REQUIRED: AlertTriangle,
  HUMAN_APPROVED: CheckCircle2,
  REPORT_GENERATED: FileText,
  INVESTIGATION_COMPLETED: CheckCircle2,
  INVESTIGATION_FAILED: AlertTriangle,
};

const label = (t: string) => t.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());

interface TimelineProps {
  events: InvestigationEvent[];
  isInvestigating: boolean;
}

export function Timeline({ events, isInvestigating }: TimelineProps) {
  if (events.length === 0) {
    return (
      <div className="card p-6 text-center text-sm text-fg-3">
        {isInvestigating ? "Waiting for the first agent event…" : "No events recorded yet."}
      </div>
    );
  }

  return (
    <ol className="relative">
      {events.map((event, i) => {
        const Icon = EVENT_ICONS[event.event_type as InvestigationEventType] ?? Clock;
        const failed = !event.success || event.event_type === "INVESTIGATION_FAILED";
        const attention = event.event_type === "HUMAN_APPROVAL_REQUIRED";
        const color = failed ? "var(--danger)" : attention ? "var(--warning)" : "var(--accent)";
        const isLast = i === events.length - 1 && !isInvestigating;

        return (
          <li key={event.id} className="relative flex gap-4 pb-5 animate-fade-up" style={{ animationDelay: `${Math.min(i, 8) * 30}ms` }}>
            {!isLast && (
              <span className="absolute left-[13px] top-7 bottom-0 w-px" style={{ background: "var(--border)" }} aria-hidden />
            )}
            <span
              className="relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-sm border"
              style={{ background: "var(--surface)", borderColor: "var(--border-strong)", color }}
            >
              <Icon className="h-3.5 w-3.5" />
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="text-sm font-medium text-fg">{label(event.event_type)}</span>
                {event.tool_name && <span className="code rounded-sm px-1.5 py-0.5 text-fg-2" style={{ background: "var(--surface-3)" }}>{event.tool_name}</span>}
                {failed && <span className="badge badge-danger">Failed</span>}
                <time className="ml-auto text-xs tabular-nums text-fg-3">
                  {new Date(event.timestamp).toLocaleTimeString()}
                </time>
              </div>
              {event.summary && <p className="mt-1 text-sm text-fg-2">{event.summary}</p>}
            </div>
          </li>
        );
      })}

      {isInvestigating && (
        <li className="relative flex gap-4">
          <span
            className="pulse-ring relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-sm border"
            style={{ background: "var(--accent-soft)", borderColor: "var(--accent)" }}
          >
            <span className="spinner" style={{ color: "var(--accent)", width: 10, height: 10 }} />
          </span>
          <div className="pt-1 text-sm text-fg-2">Agent is collecting and testing evidence…</div>
        </li>
      )}
    </ol>
  );
}
