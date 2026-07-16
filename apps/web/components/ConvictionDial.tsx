"use client";

/** Radial conviction gauge (VT-A): composite of the AI fund's debate-derived
 *  confidence and the quant desk's empirical backtest score. */
export default function ConvictionDial({
  score,
  size = 56,
  label = "conviction",
}: {
  score: number | null;
  size?: number;
  label?: string;
}) {
  const r = (size - 8) / 2;
  const c = 2 * Math.PI * r;
  const pct = score != null ? Math.max(0, Math.min(1, score)) : 0;
  const color =
    score == null
      ? "var(--border)"
      : pct >= 0.65
        ? "var(--gain)"
        : pct >= 0.45
          ? "var(--gold)"
          : "var(--loss)";
  return (
    <div className="flex flex-col items-center" title={`${label}: ${score != null ? Math.round(pct * 100) + "%" : "n/a"}`}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
        <circle
          cx={size / 2} cy={size / 2} r={r} fill="none"
          stroke="var(--border)" strokeWidth="4"
        />
        <circle
          cx={size / 2} cy={size / 2} r={r} fill="none"
          stroke={color} strokeWidth="4" strokeLinecap="round"
          strokeDasharray={`${c * pct} ${c}`}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
        <text
          x="50%" y="50%" dominantBaseline="central" textAnchor="middle"
          fontSize={size * 0.28} fontFamily="var(--font-mono, monospace)"
          fill={score != null ? "var(--ink-1)" : "var(--ink-3)"}
        >
          {score != null ? Math.round(pct * 100) : "—"}
        </text>
      </svg>
      <span className="text-[9px] tracking-wider uppercase" style={{ color: "var(--ink-3)" }}>
        {label}
      </span>
    </div>
  );
}
