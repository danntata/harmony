"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Disclaimer from "../../components/Disclaimer";
import { authFetch, getToken } from "../../lib/auth";

type Item = {
  ticker: string;
  timeframe: string;
  auto_analyze: boolean;
  est_cost_per_day: number | null;
  added_at: string;
  decision: { rating?: number; action?: string } | null;
  last_analyzed: string | null;
};

type PendingConfirm = {
  ticker: string;
  timeframe: string;
  runs_per_day: number;
  est_cost_per_day_usd: number;
};

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD",
  sell: "SELL", strong_sell: "STRONG SELL",
};

export default function WatchlistPage() {
  const router = useRouter();
  const [items, setItems] = useState<Item[]>([]);
  const [ticker, setTicker] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [confirm, setConfirm] = useState<PendingConfirm | null>(null);

  async function load() {
    const res = await authFetch("/v1/watchlist");
    setItems((await res.json()).items ?? []);
    setLoaded(true);
  }

  useEffect(() => {
    if (!getToken()) {
      router.push("/login");
      return;
    }
    load().catch(() => setLoaded(true));
  }, [router]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!ticker.trim()) return;
    await authFetch(`/v1/watchlist/${ticker.trim().toUpperCase()}`, { method: "PUT" });
    setTicker("");
    load();
  }

  async function remove(symbol: string) {
    await authFetch(`/v1/watchlist/${symbol}`, { method: "DELETE" });
    load();
  }

  async function configure(symbol: string, timeframe: string, auto: boolean, confirmed = false) {
    const res = await authFetch(`/v1/watchlist/${symbol}/config`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ timeframe, auto_analyze: auto, confirm_cost: confirmed }),
    });
    if (res.status === 422 && auto) {
      const body = await res.json();
      setConfirm({ ticker: symbol, timeframe, ...body.detail });
      return;
    }
    setConfirm(null);
    load();
  }

  async function analyze(symbol: string) {
    const res = await authFetch("/v1/analyses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: symbol }),
    });
    if (res.ok) {
      const { id } = await res.json();
      router.push(`/command-center/${id}`);
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="glass flex flex-wrap items-center gap-4 px-5 py-3">
        <h1 className="font-display text-2xl">Watchlist</h1>
        <form onSubmit={add} className="ml-auto flex gap-2">
          <input
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            placeholder="Add ticker"
            className="glass px-3 py-1.5 text-sm font-mono outline-none"
            aria-label="Add ticker"
          />
          <button
            type="submit"
            className="rounded-xl px-4 py-1.5 text-sm font-semibold"
            style={{ background: "var(--steel)", color: "var(--ground)" }}
          >
            Add
          </button>
        </form>
      </div>

      {!loaded ? (
        <div className="glass p-8 text-sm" style={{ color: "var(--ink-3)" }}>Loading…</div>
      ) : items.length === 0 ? (
        <div className="glass p-8">
          <p className="font-display text-xl mb-2">Nothing watched yet</p>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>
            Add tickers to track their latest AI ratings and run analyses in one tap.
          </p>
        </div>
      ) : (
        <ul className="flex flex-col gap-2">
          {items.map((item) => (
            <li
              key={item.ticker}
              className="glass flex flex-wrap items-center gap-4 px-4 py-3 text-sm"
            >
              <a
                href={`/research/${item.ticker}`}
                className="font-mono font-bold text-base hover:underline"
              >
                {item.ticker}
              </a>
              {item.decision?.rating ? (
                <span style={{ color: "var(--gold)" }}>
                  {"★".repeat(item.decision.rating)}
                  <span style={{ color: "var(--border)" }}>
                    {"★".repeat(5 - (item.decision.rating ?? 0))}
                  </span>
                </span>
              ) : (
                <span className="text-xs" style={{ color: "var(--ink-3)" }}>
                  not analyzed yet
                </span>
              )}
              {item.decision?.action && (
                <span className="text-xs font-semibold uppercase" style={{ color: "var(--ink-2)" }}>
                  {ACTION_LABEL[item.decision.action] ?? item.decision.action}
                </span>
              )}
              {item.last_analyzed && (
                <span className="text-xs" style={{ color: "var(--ink-3)" }}>
                  analyzed {new Date(item.last_analyzed).toLocaleDateString()}
                </span>
              )}
              <span className="ml-auto flex items-center gap-3">
                <select
                  value={item.timeframe}
                  onChange={(e) => configure(item.ticker, e.target.value, item.auto_analyze, true)}
                  className="glass px-1.5 py-0.5 font-mono text-xs"
                  aria-label={`Timeframe for ${item.ticker}`}
                >
                  {["15m", "1h", "4h", "1d"].map((tf) => (
                    <option key={tf} value={tf}>{tf.toUpperCase()}</option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => configure(item.ticker, item.timeframe, !item.auto_analyze)}
                  className="text-xs"
                  title={item.auto_analyze ? `auto-analyzing every ${item.timeframe} candle (~$${item.est_cost_per_day}/day)` : "enable candle-close auto-analysis"}
                  style={{ color: item.auto_analyze ? "var(--gold)" : "var(--ink-3)" }}
                >
                  {item.auto_analyze ? "⏻ auto ON" : "⏻ auto"}
                </button>
                <button
                  type="button"
                  onClick={() => analyze(item.ticker)}
                  className="rounded-xl px-3 py-1 text-xs font-semibold"
                  style={{ background: "var(--steel)", color: "var(--ground)" }}
                >
                  Run analysis
                </button>
                <button
                  type="button"
                  onClick={() => remove(item.ticker)}
                  aria-label={`Remove ${item.ticker}`}
                  className="text-xs underline"
                  style={{ color: "var(--ink-3)" }}
                >
                  remove
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {confirm && (
        <div className="glass border-l-4 p-4 text-sm" style={{ borderLeftColor: "var(--gold)" }}>
          <p>
            Auto-analyzing <b className="font-mono">{confirm.ticker}</b> at{" "}
            <b>{confirm.timeframe.toUpperCase()}</b> runs{" "}
            <b>{confirm.runs_per_day}×/day</b> — estimated{" "}
            <b className="font-mono">${confirm.est_cost_per_day_usd}/day</b> in engine cost.
          </p>
          <span className="mt-2 flex gap-3">
            <button
              type="button"
              onClick={() => configure(confirm.ticker, confirm.timeframe, true, true)}
              className="rounded-xl px-4 py-1.5 text-xs font-semibold"
              style={{ background: "var(--gold)", color: "var(--ground)" }}
            >
              Confirm ~${confirm.est_cost_per_day_usd}/day
            </button>
            <button type="button" onClick={() => setConfirm(null)} className="text-xs underline" style={{ color: "var(--ink-3)" }}>
              cancel
            </button>
          </span>
        </div>
      )}
      <Disclaimer />
    </div>
  );
}
