"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Disclaimer from "../../components/Disclaimer";
import { authFetch, getToken } from "../../lib/auth";

type Item = {
  ticker: string;
  added_at: string;
  decision: { rating?: number; action?: string } | null;
  last_analyzed: string | null;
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
      <Disclaimer />
    </div>
  );
}
