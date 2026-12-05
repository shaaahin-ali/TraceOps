/**
 * The signature graphic: how an investigation narrows from a symptom to a root cause.
 * It illustrates the built-in demo scenario; it is not live data.
 * Two layouts so the labels stay readable on phones.
 */

type Node = { x: number; y: number; label: string; kind?: "symptom" | "cause" | "ruledOut" };
type Layout = { viewBox: string; nodes: Node[]; branches: string[]; cause: string };

const WIDE: Layout = {
  viewBox: "0 0 640 290",
  nodes: [
    { x: 24, y: 150, label: "Latency up 300%", kind: "symptom" },
    { x: 240, y: 55, label: "Memory pressure", kind: "ruledOut" },
    { x: 240, y: 150, label: "DB connections 100/100" },
    { x: 240, y: 245, label: "Slow upstream API", kind: "ruledOut" },
    { x: 470, y: 105, label: "Pool timeout errors" },
    { x: 470, y: 215, label: "db_pool_size=None", kind: "cause" },
  ],
  branches: ["M24 150 C115 150 140 55 240 55", "M24 150 C115 150 140 245 240 245", "M240 150 C330 150 365 105 470 105"],
  cause: "M24 150 L240 150 C330 150 365 215 470 215",
};

const TALL: Layout = {
  viewBox: "0 0 340 420",
  nodes: [
    { x: 170, y: 24, label: "Latency up 300%", kind: "symptom" },
    { x: 60, y: 140, label: "Memory", kind: "ruledOut" },
    { x: 170, y: 190, label: "DB connections 100/100" },
    { x: 280, y: 140, label: "Upstream", kind: "ruledOut" },
    { x: 80, y: 300, label: "Pool timeouts" },
    { x: 240, y: 370, label: "db_pool_size=None", kind: "cause" },
  ],
  branches: ["M170 24 C170 85 60 75 60 140", "M170 24 C170 85 280 75 280 140", "M170 190 C170 250 80 235 80 300"],
  cause: "M170 24 L170 190 C170 275 240 285 240 370",
};

function Graph({ layout, className }: { layout: Layout; className: string }) {
  return (
    <svg viewBox={layout.viewBox} className={className} role="img"
      aria-label="Example trace: a latency spike leads through exhausted database connections to a configuration change">
      {layout.branches.map((d) => <path key={d} d={d} className="trace-edge" />)}
      <path d={layout.cause} className="trace-path" />
      <path d={layout.cause} className="trace-live" pathLength={100} />
      {layout.nodes.map((n) => (
        <g key={n.label}>
          {n.kind === "cause" && <circle cx={n.x} cy={n.y} r="16" fill="none" stroke="#fff" strokeOpacity="0.3" />}
          <circle cx={n.x} cy={n.y} r="7"
            fill={n.kind === "cause" ? "#fff" : "#000"}
            stroke={n.kind === "symptom" ? "var(--danger)" : n.kind === "ruledOut" ? "#5c5c63" : "#fff"} strokeWidth="2" />
          <text x={n.x} y={n.y + 32} textAnchor={n.x < 40 ? "start" : "middle"} dx={n.x < 40 ? -10 : 0}
            fill={n.kind === "ruledOut" ? "var(--text-3)" : "var(--text-2)"}
            stroke="#000" strokeWidth="5" paintOrder="stroke" fontSize="13" fontFamily="var(--mono)">{n.label}</text>
        </g>
      ))}
    </svg>
  );
}

export function TraceTree({ className = "" }: { className?: string }) {
  return (
    <div className={className}>
      <Graph layout={WIDE} className="hidden w-full sm:block" />
      <Graph layout={TALL} className="mx-auto block w-full max-w-xs sm:hidden" />
    </div>
  );
}
