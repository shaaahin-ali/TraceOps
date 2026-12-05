"use client";

/**
 * Badge Components
 * =================
 * Status, severity, hypothesis, risk and recommendation pills.
 * Colour is semantic only: red = danger, amber = attention, green = good,
 * blue = in progress, grey = neutral.
 */

import clsx from "clsx";

type Tone = "neutral" | "accent" | "success" | "warning" | "orange" | "danger";

function Pill({ tone, children, dot = false }: { tone: Tone; children: React.ReactNode; dot?: boolean }) {
  return (
    <span className={clsx("badge", `badge-${tone}`)}>
      {dot && <span className="dot" aria-hidden />}
      {children}
    </span>
  );
}

const title = (s: string) => s.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());

export function StatusBadge({ status }: { status: string }) {
  const tone: Tone =
    status === "INVESTIGATING" ? "accent"
    : status === "RESOLVED" || status === "CLOSED" ? "success"
    : "warning";
  return <Pill tone={tone} dot>{title(status)}</Pill>;
}

export function SeverityBadge({ severity }: { severity: string }) {
  const tone: Tone =
    severity === "CRITICAL" ? "danger"
    : severity === "HIGH" ? "orange"
    : severity === "MEDIUM" ? "warning"
    : "neutral";
  return <Pill tone={tone}>{severity}</Pill>;
}

export function HypothesisBadge({ status }: { status: string }) {
  if (!status) return null;
  const tone: Tone =
    status === "SUPPORTED" ? "success"
    : status === "PARTIALLY_SUPPORTED" ? "warning"
    : status === "PENDING" || status === "TESTING" ? "neutral"
    : "danger";
  return <Pill tone={tone}>{title(status)}</Pill>;
}

export function RiskBadge({ level }: { level: string }) {
  const tone: Tone = level === "HIGH" ? "danger" : level === "MEDIUM" ? "warning" : "success";
  return <Pill tone={tone}>{title(level)} risk</Pill>;
}

export function RecStatusBadge({ status }: { status: string }) {
  const tone: Tone =
    status === "APPROVED" ? "success"
    : status === "REJECTED" ? "danger"
    : status === "SIMULATED" ? "neutral"
    : "accent";
  return <Pill tone={tone}>{title(status)}</Pill>;
}

export function LevelBadge({ level }: { level: string }) {
  const tone: Tone =
    ["ERROR", "CRITICAL", "FATAL"].includes(level) ? "danger"
    : level === "WARN" ? "warning"
    : "neutral";
  return <Pill tone={tone}>{level}</Pill>;
}

export function SourceBadge({ source }: { source: string }) {
  return <Pill tone="neutral">{title(source)}</Pill>;
}
