"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { relTime } from "../../lib/format";

/* Research index — the way into an instrument's file. Deliberately thin: the
   substance lives on /research/[ticker], and ⌘K reaches it faster than any
   list. This page exists so the rail entry has somewhere to land, and so a
   principal without a symbol in mind can see what the desk already covers. */

type WatchItem = {
  ticker: string; timeframe: string; last_analyzed: string | null;
  decision: { action?: string; rating?: number } | null;
};

type Run = { ticker: string; asset_class: string; created_at: string; status: string };

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD",
  sell: "SELL", strong_sell: "STRONG SELL",
};

function actionTone(a?: string) {
  if (!a) return "neutral";
  if (a.includes("buy")) return "gain";
  if (a.includes("sell")) return "loss";
  return "neutral";
}

export default function ResearchIndex() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [watch, setWatch] = useState<WatchItem[] | null>(null);
  const [covered, setCovered] = useState<{ ticker: string; asset_class: string; when: string }[]>([]);

  const load = useCallback(() => {
    authFetch("/v1/watchlist")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setWatch(d.items ?? []))
      .catch(() => setWatch([]));

    authFetch("/v1/analyses?limit=100")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => {
        // Most recent run per instrument — the desk's actual coverage.
        const seen = new Map<string, { ticker: string; asset_class: string; when: string }>();
        for (const r of (d.items ?? []) as Run[]) {
          if (r.status !== "completed") continue;
          if (!seen.has(r.ticker)) {
            seen.set(r.ticker, { ticker: r.ticker, asset_class: r.asset_class, when: r.created_at });
          }
        }
        setCovered([...seen.values()].slice(0, 24));
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  function open(e: React.FormEvent) {
    e.preventDefault();
    const t = query.trim().toUpperCase();
    if (t) router.push(`/research/${encodeURIComponent(t)}`);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Intelligence</p>
          <h1 className="page-head__title mt-1">Research</h1>
          <p className="page-head__sub">
            Open an instrument’s file — the house view, every analyst desk, the
            debate, and how the verdict has moved over time.
          </p>
        </div>
      </div>

      <section className="card card--accent" aria-labelledby="open-h">
        <div className="card__head">
          <h2 className="card__title" id="open-h">Open an instrument</h2>
          <span className="t-2xs dim">
            or press <span className="kbd">⌘K</span>
          </span>
        </div>
        <form className="row gap-3 row--wrap" onSubmit={open}>
          <div className="field" style={{ flex: "1 1 16rem" }}>
            <input
              className="field__input"
              value={query}
              onChange={(e) => setQuery(e.target.value.toUpperCase())}
              placeholder="NVDA, XAUUSD, EURUSD, BTCUSD…"
              aria-label="Instrument symbol"
              maxLength={20}
            />
          </div>
          <button type="submit" className="btn btn--primary" disabled={!query.trim()}>
            Open file
          </button>
        </form>
      </section>

      <section className="grid g-12" aria-labelledby="cov-h">
        <div className="card card--flush col-6">
          <div className="card__head">
            <h2 className="card__title" id="cov-h">On the watchlist</h2>
            <a className="btn btn--ghost btn--sm" href="/dashboard">Manage</a>
          </div>
          {watch?.length ? (
            <div className="table-wrap table-wrap--scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Instrument</th>
                    <th scope="col">Verdict</th>
                    <th scope="col" className="tr">Analysed</th>
                  </tr>
                </thead>
                <tbody>
                  {watch.map((w) => (
                    <tr key={`${w.ticker}-${w.timeframe}`}>
                      <td>
                        <a href={`/research/${w.ticker}`} className="table__sym">{w.ticker}</a>{" "}
                        <span className="table__sub">{w.timeframe}</span>
                      </td>
                      <td>
                        <span className={`pill pill--${actionTone(w.decision?.action)}`}>
                          {ACTION_LABEL[String(w.decision?.action)] ?? "—"}
                        </span>
                      </td>
                      <td className="num tr">{relTime(w.last_analyzed)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty" style={{ padding: "var(--sp-8)" }}>
              <p className="empty__title">Nothing watched</p>
              <p className="empty__body">
                Watch an instrument from its file and the desk will keep it current.
              </p>
            </div>
          )}
        </div>

        <div className="card col-6">
          <div className="card__head">
            <h2 className="card__title">Covered by the desk</h2>
            <span className="t-2xs dim">{covered.length}</span>
          </div>
          {covered.length ? (
            <div className="row row--wrap gap-2 list-scroll">
              {covered.map((c) => (
                <a
                  key={c.ticker}
                  href={`/research/${c.ticker}`}
                  className="chip"
                  title={`${c.asset_class} · ${relTime(c.when)}`}
                >
                  {c.ticker}
                </a>
              ))}
            </div>
          ) : (
            <div className="empty">
              <p className="empty__title">No coverage yet</p>
              <p className="empty__body">
                Instruments the desk has completed a run on will be listed here.
              </p>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
