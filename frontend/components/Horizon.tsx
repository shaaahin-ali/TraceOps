/** Backdrop: lines converging on a horizon, with two rising ridges at the edges. */
export function Horizon({ className = "" }: { className?: string }) {
  const floor = Array.from({ length: 41 }, (_, i) => -1920 + i * 96);
  const ridges = Array.from({ length: 14 }, (_, i) => i);
  return (
    <svg viewBox="0 0 1440 520" preserveAspectRatio="xMidYMax slice" className={`pointer-events-none ${className}`} aria-hidden>
      <defs>
        <linearGradient id="hz-floor" x1="0" y1="300" x2="0" y2="520" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fff" stopOpacity="0" />
          <stop offset="0.5" stopColor="#fff" stopOpacity="0.22" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="hz-ridge" x1="0" y1="0" x2="720" y2="0" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fff" stopOpacity="0.4" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      {floor.map((x) => <path key={x} d={`M720 270 L${x + 720} 520`} stroke="url(#hz-floor)" fill="none" />)}
      {[0, 1].map((side) => (
        <g key={side} transform={side ? "translate(1440 0) scale(-1 1)" : undefined}>
          {ridges.map((i) => (
            <path key={i} d={`M0 ${30 + i * 20} C ${180 + i * 8} ${90 + i * 18}, ${250 + i * 10} 340, 720 ${330 + i * 6}`}
              stroke="url(#hz-ridge)" strokeOpacity={1 - i / 18} fill="none" />
          ))}
        </g>
      ))}
    </svg>
  );
}
