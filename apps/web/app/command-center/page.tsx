"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { relTime } from "../../lib/format";

/* Command Center index — every run the desk has made, and the door to start
   another. The per-run detail lives at /command-center/[id]. */

type Run = {
  id: string;
  ticker: string;
  asset_class: string;
  timeframe: string;
  source: string;
  status: string;
  current_node: string | null;
  created_at: string;
  completed_at: string | null;
  error: string | null;
};

const VIEWS = ["running", "completed", "all"] as const;
type View = (typeof VIEWS)[number];

const TIMEFRAMES = ["15m", "1h", "4h", "1d"] as const;

function statusPill(r: Run) {
  if (r.status === "failed") return <span className="pill pill--loss">Failed</span>;
  if (r.status === "completed") return <span className="pill pill--gain">Complete</span>;
  if (r.status === "running") return <span className="live">Running</span>;
  return <span className="pill pill--outline">Queued</span>;
}

export default function CommandCenterIndex() {
  const router = useRouter();
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [view, setView] = useState<View>("all");
  const [ticker, setTicker] = useState("");
  const [tf, setTf] = useState<(typeof TIMEFRAMES)[number]>("1d");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    authFetch("/v1/analyses?limit=100")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setRuns(d.items ?? []))
      .catch(() => setRuns([]));
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
    const t = setInterval(load, 5_000); // runs advance; keep the list live
    return () => clearInterval(t);
  }, [load, router]);

  async function launch(e: React.FormEvent) {
    e.preventDefault();
    const symbol = ticker.trim().toUpperCase();
    if (!symbol) return;
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch("/v1/analyses", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker: symbol, timeframe: tf }),
      });
      if (res.status === 429) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail ?? "Rate limit reached — try again shortly.");
      }
      if (!res.ok) throw new Error(`The desk refused the request (${res.status}).`);
      const { id } = await res.json();
      router.push(`/command-center/${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
      setBusy(false);
    }
  }

  const visible = (runs ?? []).filter((r) =>
    view === "all" ? true
      : view === "running" ? ["queued", "running"].includes(r.status)
        : ["completed", "failed"].includes(r.status),
  );
  const liveCount = (runs ?? []).filter((r) => ["queued", "running"].includes(r.status)).length;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Intelligence</p>
          <h1 className="page-head__title mt-1">Command Center</h1>
          <p className="page-head__sub">
            Five agent teams study one instrument and argue to a verdict. Watch
            it happen, or read the trail afterwards.
          </p>
        </div>
        <div className="page-head__actions">
          {liveCount > 0 ? <span className="live">{liveCount} running</span> : null}
        </div>
      </div>

      {/* ---------- Launch ---------- */}
      <section className="card card--accent" aria-labelledby="launch-h">
        <div className="card__head">
          <h2 className="card__title" id="launch-h">Run an analysis</h2>
          <span className="t-2xs dim">
            or press <span className="kbd">⌘K</span> and type “gold h4”
          </span>
        </div>

        <form className="row gap-3 row--wrap" onSubmit={launch}>
          <div className="field" style={{ flex: "1 1 14rem" }}>
            <input
              className="field__input"
              value={ticker}
              onChange={(e) => setTicker(e.target.value.toUpperCase())}
              placeholder="Instrument — NVDA, XAUUSD, EURUSD…"
              aria-label="Instrument"
              maxLength={20}
            />
          </div>

          <div className="segmented" role="group" aria-label="Timeframe">
            {TIMEFRAMES.map((t) => (
              <button
                key={t}
                type="button"
                className="segmented__btn"
                aria-pressed={tf === t}
                onClick={() => setTf(t)}
              >
                {t}
              </button>
            ))}
          </div>

          <button type="submit" className="btn btn--primary" disabled={busy || !ticker.trim()}>
            {busy ? "Starting…" : "Analyse"}
          </button>
        </form>

        {error ? (
          <p className="t-sm mt-3">
            <span className="pill pill--loss">Not started</span>{" "}
            <span className="muted">{error}</span>
          </p>
        ) : (
          <p className="t-2xs dim mt-3">
            Anchored to the last closed candle of the chosen timeframe — never a
            forming bar.
          </p>
        )}
      </section>

      {/* ---------- Runs ---------- */}
      <section className="card card--flush" aria-labelledby="runs-h">
        <div className="card__head">
          <h2 className="card__title" id="runs-h">Runs</h2>
          <div className="segmented" role="group" aria-label="Filter runs">
            {VIEWS.map((v) => (
              <button
                key={v}
                type="button"
                className="segmented__btn"
                aria-pressed={view === v}
                onClick={() => setView(v)}
              >
                {v}
              </button>
            ))}
          </div>
        </div>

        {runs === null ? (
          <div className="empty" style={{ padding: "var(--sp-8)" }}>
            <p className="empty__body">Loading the desk’s history…</p>
          </div>
        ) : visible.length === 0 ? (
          <div className="empty" style={{ padding: "var(--sp-8)" }}>
            <p className="empty__title">
              {view === "running" ? "Nothing running" : "No runs yet"}
            </p>
            <p className="empty__body">
              {view === "running"
                ? "Start one above, and the agents’ reasoning streams in live."
                : "Every analysis the desk has made will be listed here."}
            </p>
          </div>
        ) : (
          <div className="table-wrap table-wrap--scroll">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Instrument</th>
                  <th scope="col">Status</th>
                  <th scope="col">Stage</th>
                  <th scope="col">Source</th>
                  <th scope="col" className="tr">Started</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <a href={`/command-center/${r.id}`} className="table__sym">{r.ticker}</a>{" "}
                      <span className="table__sub">{r.timeframe} · {r.asset_class}</span>
                    </td>
                    <td>{statusPill(r)}</td>
                    <td className="t-xs dim truncate" style={{ maxWidth: "14rem" }}>
                      {r.status === "failed"
                        ? (r.error ?? "engine error")
                        : (r.current_node ?? (r.status === "completed" ? "verdict delivered" : "—"))}
                    </td>
                    <td>
                      <span className="pill pill--neutral">{r.source}</span>
                    </td>
                    <td className="num tr">{relTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
