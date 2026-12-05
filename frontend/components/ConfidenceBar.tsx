"use client";

/**
 * ConfidenceBar Component
 * ========================
 *   ≥80  strong   (green)
 *   ≥60  moderate (blue)
 *   <60  weak     (amber)
 */

interface ConfidenceBarProps {
  /** Score from 0 to 100 */
  score: number;
  /** Show numeric label on right. Defaults to true. */
  showLabel?: boolean;
}

export function confidenceColor(score: number) {
  return score >= 80 ? "var(--success)" : score >= 60 ? "var(--accent)" : "var(--warning)";
}

export function ConfidenceBar({ score, showLabel = true }: ConfidenceBarProps) {
  const clamped = Math.min(100, Math.max(0, score));
  const color = confidenceColor(score);
  return (
    <div className="flex items-center gap-3">
      <div
        className="h-2 flex-1 overflow-hidden"
        style={{ background: "var(--surface-3)", maskImage: "repeating-linear-gradient(90deg, #000 0 8px, transparent 8px 11px)" }}
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(clamped)}
        aria-label="Confidence"
      >
        <div
          className="h-full"
          style={{ width: `${clamped}%`, background: color, transition: "width 600ms var(--ease)" }}
        />
      </div>
      {showLabel && (
        <span className="code w-14 text-right font-medium tabular-nums" style={{ color }}>
          {score.toFixed(0)}/100
        </span>
      )}
    </div>
  );
}
