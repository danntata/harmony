"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Disclaimer from "../components/Disclaimer";
import { authFetch, getToken } from "../lib/auth";

type Dashboard = {
  portfolio: {
    total_value: number;
    day_pnl: number;
    day_pnl_pct: number | null;
    month_pct: number | null;
    allocation: { ticker: string; weight_pct: number; value: number }[];
    risk: {
      top_position: { ticker: string; weight_pct: number } | null;
      concentration_warning: boolean;
      diversification_score: number | null;
      sharpe: number | null;
      sharpe_status: string;
    };
    spark: { date: string; value: number }[];
  } | null;
  watchlist: { ticker: string; decision: { rating?: number; action?: string } | null }[];
  ai_conviction: { ticker: string; rating: number; action: string }[];
  divergences: { ticker: string; message: string }[];
  active_analyses: { id: string; ticker: string; status: string; current_node: string | null }[];
};

const DONUT_COLORS = ["var(--steel)", "var(--gold)", "var(--gain)", "var(--loss)", "var(--ink-3)"];

function money(v: number | null | undefined): string {
  if (v == null) return "—";
  return v.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
}

function Sparkline({ points }: { points: { value: number }[] }) {
  if (points.length < 2)
    return (
      <p className="text-xs" style={{ color: "var(--ink-3)" }}>
        Performance curve appears after a few daily snapshots.
      </p>
    );
  const values = points.map((p) => p.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const step = 300 / (values.length - 1);
  const d = values
    .map((v, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)},${(56 - ((v - min) / span) * 48).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox="0 0 300 60" className="w-full" role="img" aria-label="Portfolio performance">
      <path d={`${d} L300,60 L0,60 Z`} fill="var(--steel)" opacity="0.14" />
      <path d={d} fill="none" stroke="var(--steel)" strokeWidth="2" />
      <circle cx="300" cy={56 - ((values[values.length - 1] - min) / span) * 48} r="3" fill="var(--steel)" />
    </svg>
  );
}

function Donut({ slices }: { slices: { ticker: string; weight_pct: number }[] }) {
  const C = 2 * Math.PI * 40;
  let offset = 0;
  return (
    <svg viewBox="0 0 120 120" className="w-28" role="img" aria-label="Allocation">
      <g transform="rotate(-90 60 60)">
        <circle cx="60" cy="60" r="40" fill="none" stroke="var(--border)" strokeWidth="14" />
        {slices.map((s, i) => {
          const len = (s.weight_pct / 100) * C;
          const el = (
            <circle
              key={s.ticker}
              cx="60" cy="60" r="40" fill="none"
              stroke={DONUT_COLORS[i % DONUT_COLORS.length]}
              strokeWidth="14"
              strokeDasharray={`${len} ${C - len}`}
              strokeDashoffset={-offset}
            />
          );
          offset += len;
          return el;
        })}
      </g>
      <text x="60" y="64" textAnchor="middle" fontSize="13" fontWeight="600" fill="var(--ink)">
        {slices.length}
      </text>
    </svg>
  );
}

export default function ExecutiveDashboard() {
  const router = useRouter();
  const [data, setData] = useState<Dashboard | null>(null);
  const [ticker, setTicker] = useState("NVDA");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // PS-A setup wizard: live registry status, admin-only, dismissible
  const [wizard, setWizard] = useState<{ required_ready: number; required_total: number; green: boolean } | null>(null);
  useEffect(() => {
    if (localStorage.getItem("harmony.wizard.dismissed")) return;
    authFetch("/v1/admin/integrations/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((s) => { if (s && !s.green) setWizard(s); })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) {
      router.push("/login");
      return;
    }
    const load = () =>
      authFetch("/v1/dashboard")
        .then((r) => r.json())
        .then(setData)
        .catch(() => {});
    load();
    const poll = setInterval(load, 30_000);
    return () => clearInterval(poll);
  }, [router]);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch("/v1/analyses", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker: ticker.trim().toUpperCase() }),
      });
      if (res.status === 429) throw new Error("Analysis limit reached — try again later.");
      if (!res.ok) throw new Error(`API responded ${res.status}`);
      const { id } = await res.json();
      router.push(`/command-center/${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
      setBusy(false);
    }
  }

  const p = data?.portfolio;
  const ACTION: Record<string, string> = {
    strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD", sell: "SELL", strong_sell: "STRONG SELL",
  };

  return (
    <div className="flex flex-col gap-5">
      {wizard && (
        <div className="glass flex flex-wrap items-center gap-3 px-4 py-2.5"
             style={{ border: "1px solid color-mix(in srgb, var(--gold) 40%, var(--border))" }}>
          <span className="text-sm">
            ⚙ Setup: <b>{wizard.required_ready} of {wizard.required_total}</b> required
            integrations configured
          </span>
          <a href="/admin" className="text-sm underline" style={{ color: "var(--gold)" }}>
            Finish in Admin → Integrations
          </a>
          <button type="button" className="ml-auto text-xs underline" style={{ color: "var(--ink-3)" }}
            onClick={() => { localStorage.setItem("harmony.wizard.dismissed", "1"); setWizard(null); }}>
            dismiss
          </button>
        </div>
      )}
      {/* stat tiles */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div className="glass p-4">
          <div className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Portfolio value
          </div>
          <div className="font-mono text-xl font-semibold">{money(p?.total_value)}</div>
        </div>
        <div className="glass p-4">
          <div className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Day P&L
          </div>
          <div
            className="font-mono text-xl font-semibold"
            style={{ color: (p?.day_pnl ?? 0) >= 0 ? "var(--gain)" : "var(--loss)" }}
          >
            {p ? `${p.day_pnl >= 0 ? "+" : ""}${money(p.day_pnl)}` : "—"}
          </div>
          {p?.day_pnl_pct != null && (
            <div className="text-xs" style={{ color: "var(--ink-3)" }}>{p.day_pnl_pct}%</div>
          )}
        </div>
        <div className="glass p-4">
          <div className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Since first snapshot
          </div>
          <div className="font-mono text-xl font-semibold">
            {p?.month_pct != null ? `${p.month_pct > 0 ? "+" : ""}${p.month_pct}%` : "—"}
          </div>
        </div>
        <div className="glass p-4">
          <div className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Sharpe
          </div>
          <div className="font-mono text-xl font-semibold">{p?.risk.sharpe ?? "—"}</div>
          {p && p.risk.sharpe == null && (
            <div className="text-[10px]" style={{ color: "var(--ink-3)" }}>{p.risk.sharpe_status}</div>
          )}
        </div>
      </div>

      {p?.risk.concentration_warning && p.risk.top_position && (
        <div className="glass border-l-4 px-4 py-2.5 text-sm" style={{ borderLeftColor: "var(--loss)" }}>
          <b>Concentration risk:</b> {p.risk.top_position.ticker} is{" "}
          {p.risk.top_position.weight_pct}% of your portfolio.
        </div>
      )}
      {data?.divergences.map((d) => (
        <div key={d.ticker} className="glass border-l-4 px-4 py-2.5 text-sm" style={{ borderLeftColor: "var(--gold)" }}>
          <b>AI divergence:</b> {d.message}{" "}
          <a href={`/research/${d.ticker}`} className="underline" style={{ color: "var(--steel)" }}>
            review →
          </a>
        </div>
      ))}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="glass p-4 lg:col-span-2">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Performance
          </h2>
          <Sparkline points={p?.spark ?? []} />
        </div>
        <div className="glass flex items-center gap-4 p-4">
          <Donut slices={p?.allocation ?? []} />
          <div className="flex flex-col gap-1 text-xs">
            {(p?.allocation ?? []).slice(0, 5).map((a, i) => (
              <span key={a.ticker}>
                <b style={{ color: DONUT_COLORS[i % DONUT_COLORS.length] }}>■</b>{" "}
                <span className="font-mono">{a.ticker}</span> {a.weight_pct}%
              </span>
            ))}
            {!p?.allocation.length && (
              <a href="/portfolio" className="underline" style={{ color: "var(--steel)" }}>
                Add holdings →
              </a>
            )}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* run analysis */}
        <section className="glass p-5">
          <h2 className="font-display text-xl mb-1">Run an analysis</h2>
          <p className="mb-4 text-sm" style={{ color: "var(--ink-2)" }}>
            Five agent teams study one ticker and stream their reasoning live.
          </p>
          <form onSubmit={run} className="flex gap-2">
            <input
              value={ticker}
              onChange={(e) => setTicker(e.target.value)}
              className="glass min-w-0 flex-1 px-3 py-2 font-mono outline-none"
              aria-label="Ticker"
            />
            <button
              type="submit"
              disabled={busy || !ticker.trim()}
              className="rounded-xl px-4 py-2 text-sm font-semibold disabled:opacity-50"
              style={{ background: "var(--steel)", color: "var(--ground)" }}
            >
              {busy ? "Starting…" : "Analyze"}
            </button>
          </form>
          {error && <p className="mt-2 text-sm" style={{ color: "var(--loss)" }}>{error}</p>}
          {data && data.active_analyses.length > 0 && (
            <ul className="mt-4 flex flex-col gap-1.5">
              {data.active_analyses.map((a) => (
                <li key={a.id}>
                  <a href={`/command-center/${a.id}`} className="flex items-center gap-2 text-sm hover:underline">
                    <span className="font-mono font-semibold">{a.ticker}</span>
                    <span className="text-xs" style={{ color: "var(--gold)" }}>
                      ● {a.status}{a.current_node ? ` · ${a.current_node}` : ""}
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* AI conviction + watchlist strip */}
        <section className="glass p-5">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            AI conviction
          </h2>
          {data?.ai_conviction.length ? (
            <ul className="flex flex-col">
              {data.ai_conviction.map((c) => (
                <li key={c.ticker} className="flex items-center gap-3 border-b py-1.5 text-sm last:border-0" style={{ borderColor: "var(--border)" }}>
                  <a href={`/research/${c.ticker}`} className="font-mono font-semibold hover:underline">{c.ticker}</a>
                  <span style={{ color: "var(--gold)" }}>
                    {"★".repeat(c.rating)}<span style={{ color: "var(--border)" }}>{"★".repeat(5 - c.rating)}</span>
                  </span>
                  <span className="ml-auto text-xs font-semibold uppercase" style={{ color: "var(--ink-2)" }}>
                    {ACTION[c.action] ?? c.action}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm" style={{ color: "var(--ink-3)" }}>
              Ratings appear once you analyze watched or held tickers.
            </p>
          )}
          <a href="/watchlist" className="mt-3 inline-block text-xs underline" style={{ color: "var(--steel)" }}>
            Manage watchlist →
          </a>
        </section>
      </div>

      <Disclaimer />
    </div>
  );
}
