"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import PriceChart from "../../../components/PriceChart";
import { authFetch, getToken } from "../../../lib/auth";
import { relTime, shortDate } from "../../../lib/format";
import type { AssetClass } from "../../../lib/instruments";

/* Research — everything the desk knows about one instrument.

   Generalised across asset classes: the mockup's research terminal was
   NVDA-specific and carried a hardcoded brand colour. Nothing here assumes
   equities; an FX pair has no earnings desk and says so. */

type Sections = {
  fundamentals?: string;
  technical?: string;
  news?: string;
  sentiment?: string;
  risk?: Record<string, unknown>;
  proposal?: Record<string, unknown>;
  debate?: unknown[];
  debate_verdict?: Record<string, unknown>;
};

type Decision = {
  action?: string; rating?: number; confidence?: number;
  horizon?: string; key_risks?: string[]; thesis_summary?: string;
};

type ReportFull = {
  id: string; analysis_id: string; ticker: string;
  asset_class?: AssetClass; trade_date: string; created_at: string;
  decision: Decision; sections: Sections;
};

type HistoryRow = {
  id: string; analysis_id: string; trade_date: string; created_at: string;
  decision?: Decision;
};

const TIMEFRAMES = ["15m", "1h", "4h", "1d"] as const;

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD",
  sell: "SELL", strong_sell: "STRONG SELL",
};

/* Which analyst desks are meaningful for this asset class. An FX pair has no
   filings to read; saying "no fundamentals" there would be a false negative. */
const DESKS: { key: keyof Sections; label: string; classes: string[] | null }[] = [
  { key: "technical", label: "Technical", classes: null },
  { key: "fundamentals", label: "Fundamentals", classes: ["equity", "index"] },
  { key: "news", label: "News", classes: null },
  { key: "sentiment", label: "Sentiment", classes: null },
];

function actionTone(a?: string) {
  if (!a) return "neutral";
  if (a.includes("buy")) return "gain";
  if (a.includes("sell")) return "loss";
  return "neutral";
}

export default function ResearchPage() {
  const { ticker: raw } = useParams<{ ticker: string }>();
  const ticker = decodeURIComponent(raw ?? "").toUpperCase();
  const router = useRouter();
  const [latest, setLatest] = useState<ReportFull | null>(null);
  const [history, setHistory] = useState<HistoryRow[]>([]);
  const [watched, setWatched] = useState(false);
  const [timeframe, setTimeframe] = useState<(typeof TIMEFRAMES)[number]>("1d");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const res = await authFetch(`/v1/research/${ticker}`);
    const body = await res.json();
    setLatest(body.latest ?? null);
    setHistory(body.history ?? []);
    setLoaded(true);
    const wl = await (await authFetch("/v1/watchlist")).json();
    setWatched((wl.items ?? []).some((i: { ticker: string }) => i.ticker === ticker));
  }, [ticker]);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load().catch(() => setLoaded(true));
  }, [load, router]);

  async function runAnalysis() {
    setBusy(true);
    try {
      const res = await authFetch("/v1/analyses", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, timeframe }),
      });
      if (res.ok) {
        const { id } = await res.json();
        router.push(`/command-center/${id}`);
      } else setBusy(false);
    } catch {
      setBusy(false);
    }
  }

  async function toggleWatch() {
    const next = !watched;
    setWatched(next);
    await authFetch(`/v1/watchlist/${ticker}`, { method: next ? "PUT" : "DELETE" })
      .catch(() => setWatched(!next));
  }

  const d = latest?.decision;
  const s = latest?.sections ?? {};
  const cls = latest?.asset_class ?? "equity";
  const desks = DESKS.filter((x) => !x.classes || x.classes.includes(cls));

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">
            <a href="/research">Research</a> · {cls}
          </p>
          <h1 className="page-head__title mt-1">{ticker}</h1>
          <p className="page-head__sub">
            {latest
              ? `House view from ${shortDate(latest.created_at)} — ${relTime(latest.created_at)}.`
              : loaded
                ? "The desk has never studied this instrument."
                : "Loading the file…"}
          </p>
        </div>
        <div className="page-head__actions">
          <button
            type="button"
            className={`btn btn--sm ${watched ? "btn--secondary" : "btn--ghost"}`}
            onClick={toggleWatch}
            aria-pressed={watched}
          >
            {watched ? "★ Watching" : "☆ Watch"}
          </button>
          <button
            type="button"
            className="btn btn--primary btn--sm"
            onClick={runAnalysis}
            disabled={busy}
          >
            {busy ? "Starting…" : "Analyse"}
          </button>
        </div>
      </div>

      {/* ---------- The chart ---------- */}
      <section className="card card--flush" aria-labelledby="chart-h">
        <div className="card__head">
          <h2 className="card__title" id="chart-h">The chart</h2>
          <div className="segmented" role="group" aria-label="Timeframe">
            {TIMEFRAMES.map((t) => (
              <button
                key={t}
                type="button"
                className="segmented__btn"
                aria-pressed={timeframe === t}
                onClick={() => setTimeframe(t)}
              >
                {t}
              </button>
            ))}
          </div>
        </div>
        <div className="matte" style={{ padding: "0 var(--sp-4) var(--sp-4)" }}>
          <PriceChart ticker={ticker} assetClass={latest?.asset_class} interval={timeframe} />
        </div>
      </section>

      {/* ---------- The house view ---------- */}
      {d ? (
        <section className="card card--raised card--accent" aria-labelledby="house-h">
          <div className="card__head">
            <div>
              <p className="label label--accent">The house view</p>
              <h2 className="card__title mt-1" id="house-h">
                {ACTION_LABEL[String(d.action)] ?? String(d.action ?? "—")}
              </h2>
            </div>
            <div className="row gap-2">
              <span className={`pill pill--${actionTone(d.action)}`}>
                Rating {d.rating ?? "—"}/5
              </span>
              {d.confidence != null ? (
                <span className="pill pill--neutral">
                  {Math.round(d.confidence * 100)}% confident
                </span>
              ) : null}
            </div>
          </div>

          {d.thesis_summary ? <p className="t-md muted">{d.thesis_summary}</p> : null}

          <div className="row row--wrap gap-2 mt-4">
            {d.horizon ? <span className="pill pill--outline">Horizon {d.horizon}</span> : null}
            {(d.key_risks ?? []).map((r) => (
              <span className="pill pill--warn" key={r}>{r}</span>
            ))}
          </div>

          {latest ? (
            <div className="row gap-2 mt-4">
              <a className="btn btn--ghost btn--sm" href={`/command-center/${latest.analysis_id}`}>
                See the reasoning
              </a>
            </div>
          ) : null}
        </section>
      ) : loaded ? (
        <section className="card">
          <div className="empty">
            <p className="empty__title">No house view yet</p>
            <p className="empty__body">
              Nothing has been analysed for {ticker}. Run the desk on it and the
              verdict, the debate and every analyst note land here.
            </p>
            <button
              type="button"
              className="btn btn--primary btn--sm mt-4"
              onClick={runAnalysis}
              disabled={busy}
            >
              {busy ? "Starting…" : `Analyse ${ticker}`}
            </button>
          </div>
        </section>
      ) : null}

      {/* ---------- By desk ---------- */}
      {latest ? (
        <section className="grid g-2 gap-4" aria-label="Analyst desks">
          {desks.map((desk) => {
            const body = s[desk.key];
            return (
              <div className="card" key={desk.key}>
                <div className="card__head">
                  <h3 className="card__title">{desk.label}</h3>
                </div>
                {typeof body === "string" && body.trim() ? (
                  <p className="t-md muted">{body}</p>
                ) : (
                  <p className="t-sm dim">
                    This desk did not report on the last run.
                  </p>
                )}
              </div>
            );
          })}
        </section>
      ) : null}

      {/* ---------- The debate ---------- */}
      {Array.isArray(s.debate) && s.debate.length ? (
        <section className="card" aria-labelledby="debate-h">
          <div className="card__head">
            <h2 className="card__title" id="debate-h">The debate</h2>
            <span className="t-2xs dim">{s.debate.length} rounds</span>
          </div>
          <div className="col gap-3">
            {(s.debate as Record<string, unknown>[]).map((r, i) => (
              <div className="card card--inset" key={i} style={{ padding: "var(--sp-3)" }}>
                <p className="label">Round {String(r.round ?? i + 1)}</p>
                <p className="t-sm mt-2">
                  <span className="pill pill--gain">Bull</span>{" "}
                  <span className="muted">{String(r.bull_summary ?? r.bull ?? "—")}</span>
                </p>
                <p className="t-sm mt-2">
                  <span className="pill pill--loss">Bear</span>{" "}
                  <span className="muted">{String(r.bear_summary ?? r.bear ?? "—")}</span>
                </p>
              </div>
            ))}
          </div>
          {s.debate_verdict ? (
            <>
              <div className="card__divider" />
              <p className="label label--accent">Research manager’s ruling</p>
              <p className="t-md muted mt-2">
                {String(
                  (s.debate_verdict as Record<string, unknown>).research_manager ?? "—",
                )}
              </p>
            </>
          ) : null}
        </section>
      ) : null}

      {/* ---------- The cadence ---------- */}
      {history.length > 1 ? (
        <section className="card card--flush" aria-labelledby="cadence-h">
          <div className="card__head">
            <h2 className="card__title" id="cadence-h">The cadence</h2>
            <span className="t-2xs dim">{history.length} runs</span>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Run</th>
                  <th scope="col">Verdict</th>
                  <th scope="col" className="tr">Rating</th>
                  <th scope="col" className="tr">When</th>
                </tr>
              </thead>
              <tbody>
                {history.map((h) => (
                  <tr key={h.id}>
                    <td>
                      <a href={`/command-center/${h.analysis_id}`} className="table__sym">
                        {shortDate(h.trade_date)}
                      </a>
                    </td>
                    <td>
                      <span className={`pill pill--${actionTone(h.decision?.action)}`}>
                        {ACTION_LABEL[String(h.decision?.action)] ?? "—"}
                      </span>
                    </td>
                    <td className="num tr">{h.decision?.rating ?? "—"}</td>
                    <td className="num tr">{relTime(h.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </>
  );
}
