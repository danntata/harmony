"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import AlphaZoo from "../../components/AlphaZoo";
import Disclaimer from "../../components/Disclaimer";
import { authFetch, getToken } from "../../lib/auth";

type Strategy = { id: string; name: string; version: number; params: { tickers: string[]; cadence: string; max_debate_rounds: number; min_rating: number } };
type Estimate = { engine_runs: number; estimated_cost_usd: number; ceiling_usd: number; over_ceiling: boolean; start: string; end: string; mode: string };
type Curve = { date: string; value: number }[];
type Backtest = {
  id: string; strategy_name: string | null; strategy_version: number | null;
  params: { tickers?: string[]; cadence?: string; start?: string; end?: string };
  status: string; progress: number; actual_cost_usd: number | null; error: string | null;
  created_at: string;
  result?: {
    equity_curve: Curve; spy_curve: Curve; total_return_pct: number;
    spy_return_pct: number | null; win_rate: number | null;
    max_drawdown_pct: number; n_trades: number;
    trades: { ticker: string; entered: string; exited: string; move_pct: number; rating: number }[];
  };
};

const inputCls = "glass px-3 py-1.5 text-sm outline-none";
const btnStyle = { background: "var(--steel)", color: "var(--ground)" } as const;

function CurveChart({ curves }: { curves: { label: string; color: string; points: Curve }[] }) {
  const all = curves.flatMap((c) => c.points.map((p) => p.value));
  if (all.length < 2) return null;
  const min = Math.min(...all);
  const max = Math.max(...all);
  const span = max - min || 1;
  const n = Math.max(...curves.map((c) => c.points.length));
  const path = (points: Curve) =>
    points
      .map((p, i) => `${i === 0 ? "M" : "L"}${((i / (n - 1)) * 360).toFixed(1)},${(84 - ((p.value - min) / span) * 72).toFixed(1)}`)
      .join(" ");
  return (
    <div>
      <svg viewBox="0 0 360 90" className="w-full" role="img" aria-label="Equity curves">
        {[0.25, 0.5, 0.75].map((y) => (
          <line key={y} x1="0" x2="360" y1={90 * y} y2={90 * y} stroke="var(--border)" strokeWidth="0.5" />
        ))}
        {curves.map((c) => (
          <path key={c.label} d={path(c.points)} fill="none" stroke={c.color} strokeWidth="1.8" />
        ))}
      </svg>
      <div className="flex gap-4 text-xs" style={{ color: "var(--ink-2)" }}>
        {curves.map((c) => (
          <span key={c.label}><b style={{ color: c.color }}>—</b> {c.label}</span>
        ))}
      </div>
    </div>
  );
}

export default function LabPage() {
  const router = useRouter();
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [backtests, setBacktests] = useState<Backtest[]>([]);
  const [selected, setSelected] = useState<Backtest | null>(null);
  const [compareWith, setCompareWith] = useState<Backtest | null>(null);
  const [estimate, setEstimate] = useState<(Estimate & { strategy_id: string }) | null>(null);
  const [form, setForm] = useState({ name: "", tickers: "NVDA, MSFT", cadence: "weekly", rounds: 1, minRating: 4 });
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [s, b] = await Promise.all([
      authFetch("/v1/lab/strategies").then((r) => r.json()),
      authFetch("/v1/lab/backtests").then((r) => r.json()),
    ]);
    setStrategies(s.items ?? []);
    setBacktests(b.items ?? []);
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load().catch(() => {});
  }, [load, router]);

  // poll while anything is running
  useEffect(() => {
    if (!backtests.some((b) => ["queued", "running"].includes(b.status))) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [backtests, load]);

  async function saveStrategy(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await authFetch("/v1/lab/strategies", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: form.name,
        params: {
          tickers: form.tickers.split(",").map((t) => t.trim()).filter(Boolean),
          cadence: form.cadence,
          max_debate_rounds: Number(form.rounds),
          min_rating: Number(form.minRating),
        },
      }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(typeof body.detail === "string" ? body.detail : "could not save strategy");
      return;
    }
    load();
  }

  async function getEstimate(strategy: Strategy) {
    setError(null);
    const res = await authFetch("/v1/lab/backtests/estimate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ strategy_id: strategy.id }),
    });
    const body = await res.json();
    if (res.ok) setEstimate({ ...body, strategy_id: strategy.id });
  }

  async function runBacktest() {
    if (!estimate) return;
    const res = await authFetch("/v1/lab/backtests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ strategy_id: estimate.strategy_id, confirm_cost: true }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(typeof body.detail === "string" ? body.detail : "backtest rejected");
    }
    setEstimate(null);
    load();
  }

  async function openResult(id: string, asCompare = false) {
    const res = await authFetch(`/v1/lab/backtests/${id}`);
    if (!res.ok) return;
    const full = await res.json();
    if (asCompare) setCompareWith(full);
    else { setSelected(full); setCompareWith(null); }
  }

  const result = selected?.result;

  return (
    <div className="flex flex-col gap-5">
      <div className="glass px-5 py-3">
        <h1 className="font-display text-2xl">Strategy Lab</h1>
        <p className="text-xs" style={{ color: "var(--ink-3)" }}>
          Backtest the research desk over a historical window: one engine
          decision per ticker per rebalance, equal-weighting everything rated
          at or above your threshold. Simulated results — not a promise.
        </p>
      </div>

      {/* strategy builder */}
      <section className="glass p-5">
        <h2 className="mb-3 font-display text-lg font-semibold">Save a strategy</h2>
        <form onSubmit={saveStrategy} className="flex flex-wrap items-center gap-2">
          <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder="Strategy name" className={`${inputCls} w-44`} aria-label="Strategy name" />
          <input required value={form.tickers} onChange={(e) => setForm({ ...form, tickers: e.target.value })}
            placeholder="Tickers, comma-separated" className={`${inputCls} w-64 font-mono`} aria-label="Tickers" />
          <select value={form.cadence} onChange={(e) => setForm({ ...form, cadence: e.target.value })} className={inputCls} aria-label="Cadence">
            <option value="weekly">weekly</option>
            <option value="monthly">monthly</option>
          </select>
          <select value={form.rounds} onChange={(e) => setForm({ ...form, rounds: Number(e.target.value) })} className={inputCls} aria-label="Debate rounds">
            {[1, 2, 3].map((n) => <option key={n} value={n}>{n} round{n > 1 ? "s" : ""}</option>)}
          </select>
          <select value={form.minRating} onChange={(e) => setForm({ ...form, minRating: Number(e.target.value) })} className={inputCls} aria-label="Min rating">
            {[3, 4, 5].map((n) => <option key={n} value={n}>buy at {n}★+</option>)}
          </select>
          <button type="submit" className="rounded-xl px-4 py-1.5 text-sm font-semibold" style={btnStyle}>
            Save
          </button>
        </form>
        {error && <p className="mt-2 text-sm" style={{ color: "var(--loss)" }}>{error}</p>}

        {strategies.length > 0 && (
          <ul className="mt-4 flex flex-col gap-1.5">
            {strategies.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-3 text-sm">
                <b>{s.name}</b>
                <span className="text-xs" style={{ color: "var(--ink-3)" }}>v{s.version}</span>
                <span className="font-mono text-xs" style={{ color: "var(--ink-2)" }}>
                  {s.params.tickers.join(" ")} · {s.params.cadence} · {s.params.max_debate_rounds}r · {s.params.min_rating}★+
                </span>
                <button type="button" onClick={() => getEstimate(s)} className="ml-auto rounded-xl px-3 py-1 text-xs font-semibold" style={btnStyle}>
                  Estimate & run
                </button>
              </li>
            ))}
          </ul>
        )}

        {estimate && (
          <div className="glass mt-4 border-l-4 p-4" style={{ borderLeftColor: estimate.over_ceiling ? "var(--loss)" : "var(--gold)" }}>
            <p className="text-sm">
              {estimate.engine_runs} engine runs over {estimate.start} → {estimate.end} ·
              estimated <b className="font-mono">${estimate.estimated_cost_usd}</b>
              {" "}(ceiling ${estimate.ceiling_usd}, {estimate.mode} engine)
            </p>
            {estimate.over_ceiling ? (
              <p className="mt-1 text-sm" style={{ color: "var(--loss)" }}>
                Over the ceiling — narrow the ticker set, range, or cadence.
              </p>
            ) : (
              <button type="button" onClick={runBacktest} className="mt-2 rounded-xl px-4 py-1.5 text-sm font-semibold" style={btnStyle}>
                Confirm ${estimate.estimated_cost_usd} & run
              </button>
            )}
            <button type="button" onClick={() => setEstimate(null)} className="ml-3 text-xs underline" style={{ color: "var(--ink-3)" }}>
              cancel
            </button>
          </div>
        )}
      </section>

      {/* runs */}
      <section className="glass p-5">
        <h2 className="mb-3 font-display text-lg font-semibold">Backtests</h2>
        {backtests.length === 0 ? (
          <p className="text-sm" style={{ color: "var(--ink-3)" }}>No backtests yet.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {backtests.map((b) => (
              <li key={b.id} className="flex flex-wrap items-center gap-3 text-sm">
                <b>{b.strategy_name ?? "ad hoc"} v{b.strategy_version ?? "?"}</b>
                <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>
                  {b.params.start} → {b.params.end}
                </span>
                {["queued", "running"].includes(b.status) ? (
                  <span className="flex h-2 w-32 overflow-hidden rounded-full" style={{ background: "var(--border)" }}>
                    <span style={{ width: `${b.progress}%`, background: "var(--gold)" }} />
                  </span>
                ) : (
                  <span className="text-xs font-semibold uppercase"
                    style={{ color: b.status === "completed" ? "var(--gain)" : "var(--loss)" }}>
                    {b.status}
                  </span>
                )}
                {b.actual_cost_usd != null && (
                  <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>${b.actual_cost_usd}</span>
                )}
                {b.status === "completed" && (
                  <span className="ml-auto flex gap-2">
                    <button type="button" onClick={() => openResult(b.id)} className="text-xs underline" style={{ color: "var(--steel)" }}>
                      view
                    </button>
                    {selected && selected.id !== b.id && (
                      <button type="button" onClick={() => openResult(b.id, true)} className="text-xs underline" style={{ color: "var(--gold)" }}>
                        compare
                      </button>
                    )}
                  </span>
                )}
                {b.error && <span className="text-xs" style={{ color: "var(--loss)" }}>{b.error.slice(0, 80)}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* result */}
      {selected && result && (
        <section className="glass p-5">
          <h2 className="mb-1 font-display text-lg font-semibold">
            {selected.strategy_name} v{selected.strategy_version}
            {compareWith && ` vs ${compareWith.strategy_name} v${compareWith.strategy_version}`}
          </h2>
          <div className="mb-3 flex flex-wrap gap-x-6 gap-y-1 font-mono text-sm">
            <span>return <b style={{ color: result.total_return_pct >= 0 ? "var(--gain)" : "var(--loss)" }}>
              {result.total_return_pct > 0 ? "+" : ""}{result.total_return_pct}%</b></span>
            {result.spy_return_pct != null && <span>SPY {result.spy_return_pct > 0 ? "+" : ""}{result.spy_return_pct}%</span>}
            <span>win rate {result.win_rate ?? "—"}%</span>
            <span>max DD {result.max_drawdown_pct}%</span>
            <span>{result.n_trades} trades</span>
          </div>
          <CurveChart
            curves={[
              { label: "strategy", color: "var(--steel)", points: result.equity_curve },
              { label: "SPY", color: "var(--ink-3)", points: result.spy_curve },
              ...(compareWith?.result
                ? [{ label: `${compareWith.strategy_name} v${compareWith.strategy_version}`, color: "var(--gold)", points: compareWith.result.equity_curve }]
                : []),
            ]}
          />
          <details className="mt-3">
            <summary className="cursor-pointer text-sm underline" style={{ color: "var(--steel)" }}>
              trades ({result.trades.length})
            </summary>
            <table className="mt-2 w-full text-xs font-mono">
              <thead>
                <tr className="text-left uppercase" style={{ color: "var(--ink-3)" }}>
                  <th>Ticker</th><th>Rating</th><th>In</th><th>Out</th><th>Move</th>
                </tr>
              </thead>
              <tbody>
                {result.trades.map((t, i) => (
                  <tr key={i} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <td className="py-1 font-bold">{t.ticker}</td>
                    <td style={{ color: "var(--gold)" }}>{t.rating}★</td>
                    <td>{t.entered}</td>
                    <td>{t.exited}</td>
                    <td style={{ color: t.move_pct >= 0 ? "var(--gain)" : "var(--loss)" }}>
                      {t.move_pct > 0 ? "+" : ""}{t.move_pct}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </section>
      )}
      <AlphaZoo />
      <Disclaimer backtest />
    </div>
  );
}
