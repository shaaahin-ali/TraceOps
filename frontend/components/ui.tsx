"use client";

/**
 * UI primitives
 * ==============
 * Small building blocks shared by every page. Visual styling lives in the
 * component classes in app/globals.css so all pages stay consistent.
 */

import { useEffect, type ReactNode, type ButtonHTMLAttributes } from "react";
import { AlertTriangle, X } from "lucide-react";
import clsx from "clsx";

type Variant = "primary" | "secondary" | "ghost" | "success" | "danger";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "sm" | "md";
  loading?: boolean;
  icon?: ReactNode;
}

export function Button({
  variant = "secondary", size = "md", loading = false, icon, children, className, disabled, ...rest
}: ButtonProps) {
  return (
    <button
      className={clsx("btn", `btn-${variant}`, size === "sm" && "btn-sm", className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <span className="spinner" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export function PageHeader({
  title, description, actions,
}: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold text-fg sm:text-3xl">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-fg-2">{description}</p>}
      </div>
      {actions && <div className="-mx-4 flex items-center gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:shrink-0 sm:px-0 sm:pb-0">{actions}</div>}
    </div>
  );
}

export function StatCard({
  label, value, hint, tone = "neutral",
}: { label: string; value: ReactNode; hint?: ReactNode; tone?: "neutral" | "accent" | "success" | "warning" | "danger" }) {
  const color = {
    neutral: "var(--text)", accent: "var(--accent)", success: "var(--success)",
    warning: "var(--warning)", danger: "var(--danger)",
  }[tone];
  return (
    <div className="card px-4 py-3 sm:px-5 sm:py-4">
      <div className="text-xs font-medium text-fg-2">{label}</div>
      <div className="readout mt-1 text-[26px] leading-8 sm:mt-2 sm:text-[34px] sm:leading-10" style={{ color }}>{value}</div>
      {hint && <div className="mt-1 text-xs text-fg-3">{hint}</div>}
    </div>
  );
}

export function EmptyState({
  icon, title, description, action,
}: { icon?: ReactNode; title: string; description?: ReactNode; action?: ReactNode }) {
  return (
    <div className="card flex flex-col items-center px-6 py-12 text-center">
      {icon && <div className="mb-3 text-fg-3">{icon}</div>}
      <div className="text-base font-medium text-fg">{title}</div>
      {description && <div className="mt-1 max-w-md text-sm text-fg-2">{description}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="mb-4 flex items-start gap-3 rounded border p-3 text-sm"
      style={{ background: "var(--danger-soft)", borderColor: "rgba(255,77,125,0.35)", color: "var(--text)" }}
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" style={{ color: "var(--danger)" }} />
      <div className="flex-1">{message}</div>
      {onRetry && <Button size="sm" variant="ghost" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

export function Skeleton({ className, style }: { className?: string; style?: React.CSSProperties }) {
  return <div className={clsx("skeleton", className)} style={style} aria-hidden />;
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="card divide-y" style={{ borderColor: "var(--border)" }} aria-busy>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex items-center gap-4 p-4" style={{ borderColor: "var(--border)" }}>
          <Skeleton className="h-5 w-16" />
          <Skeleton className="h-4 flex-1" />
          <Skeleton className="h-4 w-24" />
        </div>
      ))}
    </div>
  );
}

export function Modal({
  open, title, onClose, children, footer, width = 480,
}: {
  open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; width?: number;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="sheet fixed inset-0 z-50 flex justify-center"
      style={{ background: "rgba(2,4,10,0.82)" }}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="card w-full"
        style={{ maxWidth: width, boxShadow: "var(--shadow)" }}
      >
        <div className="sheet-grip" aria-hidden />
        <div className="flex items-center justify-between border-b px-5 py-4" style={{ borderColor: "var(--border)" }}>
          <h2 className="text-lg font-semibold">{title}</h2>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="sheet-body px-5 py-4">{children}</div>
        {footer && (
          <div className="flex flex-col-reverse gap-2 border-t px-5 py-4 sm:flex-row sm:justify-end" style={{ borderColor: "var(--border)" }}>
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "—";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (Number.isNaN(diff)) return "—";
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 86400 * 30) return `${Math.floor(diff / 86400)}d ago`;
  return new Date(iso).toLocaleDateString();
}
