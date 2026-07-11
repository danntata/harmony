"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { authFetch, getToken } from "../lib/auth";

type AnalysisRow = {
  id: string;
  ticker: string;
  status: string;
  trade_date: string;
  created_at: string;
};

export default function Launcher() {
  const router = useRouter();
  const [ticker, setTicker] = useState("NVDA");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recent, setRecent] = useState<AnalysisRow[]>([]);

  useEffect(() => {
    if (!getToken()) {
      router.push("/login");
      return;
    }
    authFetch(`/v1/analyses?limit=10`)
      .then((r) => r.json())
      .then((d) => setRecent(d.items ?? []))
      .catch(() => {});
  }, [router]);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(`/v1/analyses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker: ticker.trim().toUpperCase() }),
      });
      if (res.status === 429)
        throw new Error("Analysis limit reached — try again later.");
      if (!res.ok) throw new Error(`API responded ${res.status}`);
      const { id } = await res.json();
      router.push(`/command-center/${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <section className="glass p-8">
        <h1 className="font-display text-3xl mb-2">Run an analysis</h1>
        <p className="mb-6 text-sm" style={{ color: "var(--ink-2)" }}>
          Five agent teams — analysts, researchers, trader, risk, portfolio
          manager — study one ticker and stream their reasoning live.
        </p>
        <form onSubmit={run} className="flex gap-3">
          <input
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            placeholder="Ticker — e.g. NVDA, 0700.HK, BTC-USD"
            className="glass flex-1 px-4 py-2 font-mono outline-none focus:ring-2"
            aria-label="Ticker"
          />
          <button
            type="submit"
            disabled={busy || !ticker.trim()}
            className="px-5 py-2 rounded-xl font-semibold text-sm disabled:opacity-50"
            style={{ background: "var(--steel)", color: "var(--ground)" }}
          >
            {busy ? "Starting…" : "Analyze"}
          </button>
        </form>
        {error && (
          <p className="mt-3 text-sm" style={{ color: "var(--loss)" }}>
            {error} — is the API running? (docker compose up)
          </p>
        )}
      </section>

      {recent.length > 0 && (
        <section>
          <h2
            className="text-xs font-semibold uppercase tracking-widest mb-3"
            style={{ color: "var(--ink-3)" }}
          >
            Recent analyses
          </h2>
          <ul className="flex flex-col gap-2">
            {recent.map((a) => (
              <li key={a.id}>
                <a
                  href={`/command-center/${a.id}`}
                  className="glass flex items-center gap-4 px-4 py-2 text-sm hover:opacity-80"
                >
                  <span className="font-mono font-semibold">{a.ticker}</span>
                  <span style={{ color: "var(--ink-3)" }}>{a.trade_date}</span>
                  <span
                    className="ml-auto text-xs font-semibold uppercase"
                    style={{
                      color:
                        a.status === "completed"
                          ? "var(--gain)"
                          : a.status === "failed"
                            ? "var(--loss)"
                            : "var(--gold)",
                    }}
                  >
                    {a.status}
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
