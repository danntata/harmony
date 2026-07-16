"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import AssetBadge from "../../../components/AssetBadge";
import ConvictionDial from "../../../components/ConvictionDial";
import Disclaimer from "../../../components/Disclaimer";
import { AssetClass, formatPrice, hasPips } from "../../../lib/instruments";
import { authFetch, getToken } from "../../../lib/auth";

type Validation = {
  signal: {
    id: string; ticker: string; asset_class?: AssetClass; timeframe: string | null;
    direction: string; rating: number; confidence: number | null;
    entry_low: number | null; entry_high: number | null;
    stop_loss: number | null; take_profit: number | null;
    reasoning: string; created_at: string;
  };
  status: "pending" | "validated" | "failed" | "unavailable";
  attempts: number;
  error: string | null;
  vt_run_id: string | null;
  cache_hit: boolean;
  validated_against_at: string | null;
  metrics: {
    win_rate: number | null; expectancy: number | null;
    max_drawdown_pct: number | null; mc_confidence: number | null;
    benchmark_excess: number | null;
  };
  walk_forward: Record<string, unknown> | Array<Record<string, unknown>> | null;
  conviction_score: number | null;
  conviction_components: {
    harmony_confidence?: number | null; vt_empirical?: number | null;
    weights?: { harmony: number; empirical: number };
  };
  formula_version: string | null;
  equity_curve: unknown;
  trade_log: Array<Record<string, unknown>> | null;
  completed_at: string | null;
};

/** VT's artifact shapes vary by engine — accept number[] or {…, equity|value|balance}[] */
function toSeries(curve: unknown): number[] {
  if (!Array.isArray(curve) || curve.length < 2) return [];
  if (typeof curve[0] === "number") return curve as number[];
  if (typeof curve[0] === "object" && curve[0] !== null) {
    const key = ["equity", "value", "balance", "close"].find(
      (k) => typeof (curve[0] as Record<string, unknown>)[k] === "number",
    );
    if (key) return (curve as Record<string, unknown>[]).map((p) => p[key] as number);
  }
  return [];
}

function Sparkline({ values, height = 120, stroke = "var(--steel)", fillRef }: {
  values: number[]; height?: number; stroke?: string; fillRef?: number;
}) {
  const w = 640;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) =>
    `${(i / (values.length - 1)) * w},${height - 6 - ((v - min) / span) * (height - 12)}`,
  );
  return (
    <svg viewBox={`0 0 ${w} ${height}`} className="w-full" preserveAspectRatio="none" aria-hidden>
      {fillRef != null && (
        <line
          x1="0" x2={w}
          y1={height - 6 - ((fillRef - min) / span) * (height - 12)}
          y2={height - 6 - ((fillRef - min) / span) * (height - 12)}
          stroke="var(--border)" strokeDasharray="4 4"
        />
      )}
      <polyline points={pts.join(" ")} fill="none" stroke={stroke} strokeWidth="1.5" />
    </svg>
  );
}

function drawdownSeries(equity: number[]): number[] {
  let peak = -Infinity;
  return equity.map((v) => {
    peak = Math.max(peak, v);
    return peak > 0 ? ((v - peak) / peak) * 100 : 0;
  });
}

function rMultiples(trades: Array<Record<string, unknown>>): number[] {
  const key = ["r_multiple", "r", "pnl_r"].find((k) => trades.some((t) => typeof t[k] === "number"));
  if (key) return trades.map((t) => t[key]).filter((v): v is number => typeof v === "number");
  const pnls = trades.map((t) => t.pnl ?? t.profit ?? t.return_pct).filter((v): v is number => typeof v === "number");
  return pnls; // fall back to raw P&L units when R isn't reported
}

function Histogram({ values }: { values: number[] }) {
  const bins = 15;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const counts = new Array(bins).fill(0);
  values.forEach((v) => counts[Math.min(bins - 1, Math.floor(((v - min) / span) * bins))]++);
  const peak = Math.max(...counts, 1);
  return (
    <div className="flex h-24 items-end gap-0.5" aria-hidden>
      {counts.map((c, i) => {
        const mid = min + ((i + 0.5) / bins) * span;
        return (
          <div
            key={i}
            className="flex-1 rounded-t"
            style={{
              height: `${(c / peak) * 100}%`,
              background: mid >= 0 ? "color-mix(in srgb, var(--gain) 65%, transparent)" : "color-mix(in srgb, var(--loss) 65%, transparent)",
              minHeight: c > 0 ? 2 : 0,
            }}
            title={`${mid.toFixed(2)}: ${c}`}
          />
        );
      })}
    </div>
  );
}

function Metric({ label, value, good }: { label: string; value: string; good?: boolean | null }) {
  return (
    <div className="glass flex flex-col gap-1 p-4">
      <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>{label}</span>
      <span
        className="font-mono text-xl"
        style={{ color: good == null ? "var(--ink-1)" : good ? "var(--gain)" : "var(--loss)" }}
      >
        {value}
      </span>
    </div>
  );
}

const STATE_COPY: Record<string, { title: string; body: string }> = {
  pending: {
    title: "Quant desk is running the backtest",
    body: "The setup's exact levels are being replayed against historical data with Monte Carlo and walk-forward validation. This usually takes a few minutes — the verdict appears here automatically.",
  },
  unavailable: {
    title: "Quant validation unavailable",
    body: "The validation engine could not complete a backtest for this setup. The AI fund's verdict stands on its own; empirical validation will be retried automatically.",
  },
  failed: {
    title: "Validation failed",
    body: "The backtest could not be completed for this instrument and timeframe. The AI fund's verdict is unaffected.",
  },
};

export default function ValidationPage() {
  const { signalId } = useParams<{ signalId: string }>();
  const router = useRouter();
  const [v, setV] = useState<Validation | null>(null);
  const [notFound, setNotFound] = useState(false);

  const load = useCallback(() => {
    authFetch(`/v1/ideas/${signalId}/validation`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setV)
      .catch(() => setNotFound(true));
  }, [signalId]);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  // pending validations refresh themselves
  useEffect(() => {
    if (v?.status !== "pending") return;
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [v?.status, load]);

  const equity = useMemo(() => toSeries(v?.equity_curve), [v?.equity_curve]);
  const dd = useMemo(() => (equity.length ? drawdownSeries(equity) : []), [equity]);
  const rs = useMemo(() => (v?.trade_log?.length ? rMultiples(v.trade_log) : []), [v?.trade_log]);

  if (notFound) {
    return (
      <div className="glass p-8">
        <p className="font-display text-xl mb-2">No validation found</p>
        <p className="text-sm" style={{ color: "var(--ink-2)" }}>
          This signal has no quant validation (watch-only ideas are not backtested).
        </p>
      </div>
    );
  }
  if (!v) return <div className="glass p-8 text-sm" style={{ color: "var(--ink-3)" }}>Loading…</div>;

  const s = v.signal;
  const m = v.metrics;
  const comp = v.conviction_components ?? {};
  // components are only stored once a run completes; the AI fund's own
  // verdict exists from signal creation
  const harmonyConf = comp.harmony_confidence ?? s.confidence;
  const wfWindows: Array<Record<string, unknown>> = Array.isArray(v.walk_forward)
    ? v.walk_forward
    : v.walk_forward && Array.isArray((v.walk_forward as Record<string, unknown>).windows)
      ? ((v.walk_forward as Record<string, unknown>).windows as Array<Record<string, unknown>>)
      : [];

  return (
    <div className="flex flex-col gap-4">
      {/* header: the two verdicts side by side */}
      <div className="glass flex flex-wrap items-center gap-4 px-5 py-4">
        <div className="flex flex-col">
          <span className="flex items-center gap-2">
            <a href={`/research/${s.ticker}`} className="font-mono text-xl font-bold hover:underline">{s.ticker}</a>
            <AssetBadge assetClass={s.asset_class} />
            {s.timeframe && <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>{s.timeframe}</span>}
            <span className="font-mono text-xs font-bold" style={{ color: s.direction === "buy" ? "var(--gain)" : "var(--loss)" }}>
              {s.direction.toUpperCase()}
            </span>
          </span>
          <span className="text-xs" style={{ color: "var(--ink-3)" }}>
            Quant desk validation · {new Date(s.created_at).toLocaleString()}
          </span>
        </div>
        <div className="ml-auto flex items-center gap-6">
          <div className="flex flex-col items-center">
            <span className="font-mono text-lg">{harmonyConf != null ? `${Math.round(harmonyConf * 100)}%` : "—"}</span>
            <span className="text-[9px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>AI fund verdict</span>
          </div>
          <div className="flex flex-col items-center">
            <span className="font-mono text-lg">{comp.vt_empirical != null ? `${Math.round(comp.vt_empirical * 100)}%` : "—"}</span>
            <span className="text-[9px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>Quant desk</span>
          </div>
          <ConvictionDial score={v.conviction_score} size={64} />
        </div>
      </div>

      {v.cache_hit && v.validated_against_at && (
        <div className="glass px-5 py-2 text-xs" style={{ color: "var(--ink-2)" }}>
          ♻ Identical setup already validated — showing results from the run of{" "}
          {new Date(v.validated_against_at).toLocaleString()}.
        </div>
      )}

      {v.status !== "validated" ? (
        <div className="glass p-8">
          <p className="font-display text-xl mb-2">{STATE_COPY[v.status]?.title ?? v.status}</p>
          <p className="text-sm max-w-xl" style={{ color: "var(--ink-2)" }}>{STATE_COPY[v.status]?.body}</p>
          {v.status === "pending" && (
            <p className="mt-3 text-xs animate-pulse" style={{ color: "var(--steel)" }}>Checking for results…</p>
          )}
          {v.status !== "pending" && (
            <p className="mt-3 font-mono text-xs" style={{ color: "var(--ink-3)" }}>
              attempts: {v.attempts}{v.error ? ` · ${v.error}` : ""}
            </p>
          )}
        </div>
      ) : (
        <>
          {/* metric tiles */}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Metric label="Win rate" value={m.win_rate != null ? `${(m.win_rate * 100).toFixed(1)}%` : "—"} good={m.win_rate != null ? m.win_rate >= 0.5 : null} />
            <Metric label="Expectancy" value={m.expectancy != null ? m.expectancy.toFixed(3) : "—"} good={m.expectancy != null ? m.expectancy > 0 : null} />
            <Metric label="Max drawdown" value={m.max_drawdown_pct != null ? `${Math.abs(m.max_drawdown_pct).toFixed(1)}%` : "—"} good={m.max_drawdown_pct != null ? Math.abs(m.max_drawdown_pct) < 15 : null} />
            <Metric label="Monte Carlo conf." value={m.mc_confidence != null ? `${(m.mc_confidence * 100).toFixed(0)}%` : "—"} good={m.mc_confidence != null ? m.mc_confidence >= 0.6 : null} />
            <Metric label="vs benchmark" value={m.benchmark_excess != null ? `${m.benchmark_excess > 0 ? "+" : ""}${m.benchmark_excess.toFixed(2)}` : "—"} good={m.benchmark_excess != null ? m.benchmark_excess > 0 : null} />
          </div>

          {/* equity + drawdown */}
          {equity.length > 1 && (
            <div className="glass flex flex-col gap-1 p-5">
              <h2 className="text-sm font-semibold">Backtested equity curve</h2>
              <Sparkline values={equity} fillRef={equity[0]} />
              <h3 className="mt-3 text-xs" style={{ color: "var(--ink-3)" }}>Drawdown profile</h3>
              <Sparkline values={dd} height={60} stroke="var(--loss)" fillRef={0} />
            </div>
          )}

          {/* R distribution */}
          {rs.length > 2 && (
            <div className="glass flex flex-col gap-2 p-5">
              <h2 className="text-sm font-semibold">Trade outcome distribution</h2>
              <Histogram values={rs} />
              <span className="text-[10px]" style={{ color: "var(--ink-3)" }}>
                {rs.length} trades · green = positive, red = negative
              </span>
            </div>
          )}

          {/* walk-forward windows */}
          {wfWindows.length > 0 && (
            <div className="glass overflow-x-auto p-5">
              <h2 className="mb-2 text-sm font-semibold">Walk-forward windows</h2>
              <table className="w-full text-xs">
                <thead>
                  <tr style={{ color: "var(--ink-3)" }}>
                    {Object.keys(wfWindows[0]).slice(0, 6).map((k) => (
                      <th key={k} className="pb-1 pr-4 text-left font-normal uppercase tracking-wider text-[9px]">{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="font-mono">
                  {wfWindows.map((w, i) => (
                    <tr key={i} style={{ borderTop: "1px solid var(--border)" }}>
                      {Object.keys(wfWindows[0]).slice(0, 6).map((k) => (
                        <td key={k} className="py-1 pr-4">{String(w[k] ?? "—")}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* trade attribution */}
          {(v.trade_log?.length ?? 0) > 0 && (
            <div className="glass overflow-x-auto p-5">
              <h2 className="mb-2 text-sm font-semibold">Trade-level attribution</h2>
              <table className="w-full text-xs">
                <thead>
                  <tr style={{ color: "var(--ink-3)" }}>
                    {Object.keys(v.trade_log![0]).slice(0, 8).map((k) => (
                      <th key={k} className="pb-1 pr-4 text-left font-normal uppercase tracking-wider text-[9px]">{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="font-mono">
                  {v.trade_log!.slice(0, 50).map((t, i) => (
                    <tr key={i} style={{ borderTop: "1px solid var(--border)" }}>
                      {Object.keys(v.trade_log![0]).slice(0, 8).map((k) => (
                        <td key={k} className="py-1 pr-4">{String(t[k] ?? "—")}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {/* the setup that was tested */}
      <div className="glass flex flex-wrap gap-x-6 gap-y-1 p-5 font-mono text-xs" style={{ color: "var(--ink-2)" }}>
        <span className="w-full text-[10px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>Setup under test</span>
        {s.entry_low != null && s.entry_high != null && (
          <span>entry {formatPrice(s.asset_class, s.ticker, s.entry_low)}–{formatPrice(s.asset_class, s.ticker, s.entry_high)}</span>
        )}
        {s.stop_loss != null && <span>stop {formatPrice(s.asset_class, s.ticker, s.stop_loss)}</span>}
        {s.take_profit != null && <span>target {formatPrice(s.asset_class, s.ticker, s.take_profit)}</span>}
        {v.vt_run_id && <span style={{ color: "var(--ink-3)" }}>run {v.vt_run_id}</span>}
        {v.formula_version && <span style={{ color: "var(--ink-3)" }}>conviction formula {v.formula_version}</span>}
      </div>

      <Disclaimer leverage={hasPips(s.asset_class)} backtest />
    </div>
  );
}
