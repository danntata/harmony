"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import PriceChart from "../../../components/PriceChart";
import { authFetch, getToken } from "../../../lib/auth";
import { pct, price, relTime, shortDate } from "../../../lib/format";
import type { AssetClass } from "../../../lib/instruments";

/* Research — everything the desk knows about one instrument, at the mockup's
   density: the snapshot, the chart, the house view, the range it would trade,
   the risk desk's hand, each analyst desk, the dispatch, and the cadence of
   past verdicts.

   Generalised across asset classes — the mockup's terminal was NVDA-specific
   and carried a hardcoded brand colour. An FX pair has no filings desk and is
   not shown an empty one. */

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

type Candle = { time: string; open: number; high: number; low: number; close: number };

const TIMEFRAMES = ["15m", "1h", "4h", "1d"] as const;

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD",
  sell: "SELL", strong_sell: "STRONG SELL",
};

const DESKS: { key: keyof Sections; label: string; classes: string[] | null }[] = [
  { key: "technical", label: "Technical", classes: null },
  { key: "fundamentals", label: "Fundamentals", classes: ["equity", "index"] },
  { key: "news", label: "News", classes: null },
  { key: "sentiment", label: "Sentiment", classes: null },
];

const SPY_SECTIONS = [
  ["overview", "Overview"],
  ["range", "The range"],
  ["hand", "The hand"],
  ["desks", "By desk"],
  ["cadence", "The cadence"],
] as const;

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
  const [candles, setCandles] = useState<Candle[]>([]);
  const [watched, setWatched] = useState(false);
  const [timeframe, setTimeframe] = useState<(typeof TIMEFRAMES)[number]>("1d");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState<string>("overview");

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

  useEffect(() => {
    authFetch(`/v1/tickers/${ticker}/candles?interval=1d`)
      .then((r) => (r.ok ? r.json() : { candles: [] }))
      .then((d) => setCandles(d.candles ?? []))
      .catch(() => {});
  }, [ticker]);

  // Scrollspy — mark the section currently in view, as the mockup does.
  useEffect(() => {
    const obs = new IntersectionObserver(
      (entries) => {
        const seen = entries.filter((e) => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (seen?.target.id) setActive(seen.target.id);
      },
      { rootMargin: "-20% 0px -70% 0px" },
    );
    for (const [id] of SPY_SECTIONS) {
      const el = document.getElementById(id);
      if (el) obs.observe(el);
    }
    return () => obs.disconnect();
  }, [latest, loaded]);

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
    } catch { setBusy(false); }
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
  const proposal = s.proposal ?? null;
  const risk = s.risk ?? null;

  /* Market snapshot from the candles we already fetch for the chart. Volume is
     not in the feed, so it is not shown rather than shown as zero. */
  const snap = useMemo(() => {
    if (candles.length === 0) return null;
    const last = candles[candles.length - 1];
    const prev = candles[candles.length - 2];
    const highs = candles.map((c) => c.high);
    const lows = candles.map((c) => c.low);
    return {
      last, prev,
      changePct: prev ? ((last.close - prev.close) / prev.close) * 100 : null,
      hi: Math.max(...highs),
      lo: Math.min(...lows),
      window: candles.length,
    };
  }, [candles]);

  const entryZone = Array.isArray(proposal?.entry_zone)
    ? (proposal!.entry_zone as number[])
    : null;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">
            <a href="/research">Research</a> · {cls}
            {snap ? ` · last ${price(snap.last.close, cls)}` : ""}
          </p>
          <h1 className="page-head__title mt-1">
            {ticker}
            {snap?.changePct != null ? (
              <span
                className={`t-lg ${snap.changePct >= 0 ? "gain" : "loss"}`}
                style={{ marginLeft: "var(--sp-3)" }}
              >
                {snap.changePct >= 0 ? "▲" : "▼"} {pct(snap.changePct)}
              </span>
            ) : null}
          </h1>
          <p className="page-head__sub">
            {latest
              ? `House view from ${shortDate(latest.created_at)} — ${relTime(latest.created_at)}.`
              : loaded ? "The desk has never studied this instrument." : "Loading the file…"}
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
            type="button" className="btn btn--primary btn--sm"
            onClick={runAnalysis} disabled={busy}
          >
            {busy ? "Starting…" : "Analyse"}
          </button>
        </div>
      </div>

      {/* The document and its section rail. .spy is a sticky sidebar by
          design — rendered full-width it floats over the content. */}
      <div className="grid g-12">
        <div className="col-3">
          {latest ? (
            <nav className="spy" aria-label="Sections of this research note">
              {SPY_SECTIONS.map(([id, label]) => (
                <a
                  key={id}
                  className="spy__link"
                  href={`#${id}`}
                  aria-current={active === id ? "true" : undefined}
                >
                  {label}
                </a>
              ))}
            </nav>
          ) : null}
        </div>

        <div className="col-9 col gap-4">

      {/* ---------- Overview: snapshot + chart ---------- */}
      <section id="overview" className="card card--flush" aria-labelledby="chart-h">
        <div className="card__head">
          <h2 className="card__title" id="chart-h">{ticker} · the chart</h2>
          <div className="segmented" role="group" aria-label="Timeframe">
            {TIMEFRAMES.map((t) => (
              <button
                key={t} type="button" className="segmented__btn"
                aria-pressed={timeframe === t} onClick={() => setTimeframe(t)}
              >
                {t}
              </button>
            ))}
          </div>
        </div>

        {snap ? (
          <div className="stat-grid matte" style={{ padding: "0 var(--sp-4)" }}>
            {([
              ["Last", price(snap.last.close, cls)],
              ["Open", price(snap.last.open, cls)],
              ["High", price(snap.last.high, cls)],
              ["Low", price(snap.last.low, cls)],
              [`${snap.window}d high`, price(snap.hi, cls)],
              [`${snap.window}d low`, price(snap.lo, cls)],
            ] as const).map(([k, v]) => (
              <div className="stat" key={k}>
                <p className="label">{k}</p>
                <p className="num t-md w-600 mt-1">{v}</p>
              </div>
            ))}
          </div>
        ) : null}

        <div className="matte" style={{ padding: "var(--sp-3) var(--sp-4) var(--sp-4)" }}>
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
              verdict, the range, the risk read and every analyst note land here.
            </p>
            <button
              type="button" className="btn btn--primary btn--sm mt-4"
              onClick={runAnalysis} disabled={busy}
            >
              {busy ? "Starting…" : `Analyse ${ticker}`}
            </button>
          </div>
        </section>
      ) : null}

      {/* ---------- The range + the hand ---------- */}
      {proposal || risk ? (
        <section className="grid g-12" aria-label="Proposal and risk">
          {proposal ? (
            <div className="card col-7" id="range">
              <div className="card__head">
                <h2 className="card__title">The range</h2>
                {proposal.direction ? (
                  <span className={`pill pill--${actionTone(String(proposal.direction))}`}>
                    {String(proposal.direction).toUpperCase()}
                  </span>
                ) : null}
              </div>

              {entryZone && entryZone.length === 2 ? (
                <>
                  <p className="label">Entry zone</p>
                  <p className="stat__value stat__value--hero">
                    {price(entryZone[0], cls)}
                    <span className="stat__sup"> – {price(entryZone[1], cls)}</span>
                  </p>
                </>
              ) : null}

              <dl className="dl mt-3">
                {proposal.stop_loss != null ? (
                  <div className="dl__row">
                    <dt>Stop</dt>
                    <dd className="num loss">{price(Number(proposal.stop_loss), cls)}</dd>
                  </div>
                ) : null}
                {proposal.take_profit != null ? (
                  <div className="dl__row">
                    <dt>Target</dt>
                    <dd className="num gain">{price(Number(proposal.take_profit), cls)}</dd>
                  </div>
                ) : null}
                {proposal.magnitude_pct != null ? (
                  <div className="dl__row">
                    <dt>Size of book</dt>
                    <dd className="num">{String(proposal.magnitude_pct)}%</dd>
                  </div>
                ) : null}
                {proposal.timing ? (
                  <div className="dl__row">
                    <dt>Timing</dt>
                    <dd>{String(proposal.timing)}</dd>
                  </div>
                ) : null}
              </dl>
              <p className="t-2xs dim mt-3">
                A proposal, not an order. Nothing is staged until you approve it.
              </p>
            </div>
          ) : null}

          {risk ? (
            <div className="card col-5" id="hand">
              <div className="card__head">
                <h2 className="card__title">The hand</h2>
                {risk.verdict ? (
                  <span
                    className={`pill pill--${
                      String(risk.verdict).includes("approve") ? "gain"
                        : String(risk.verdict).includes("reject") ? "loss" : "warn"
                    }`}
                  >
                    {String(risk.verdict)}
                  </span>
                ) : null}
              </div>
              <p className="t-sm dim">What the risk desk said about taking it.</p>
              <dl className="dl mt-3">
                {Object.entries(risk)
                  .filter(([k]) => k !== "verdict")
                  .map(([k, v]) => (
                    <div className="dl__row" key={k}>
                      <dt>{k.replace(/_/g, " ")}</dt>
                      <dd>{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
                    </div>
                  ))}
              </dl>
            </div>
          ) : null}
        </section>
      ) : null}

      {/* ---------- By desk + the dispatch ---------- */}
      {latest ? (
        <section id="desks" className="grid g-2 gap-4" aria-label="Analyst desks">
          {desks.map((desk) => {
            const body = s[desk.key];
            return (
              <div className="card" key={desk.key}>
                <div className="card__head">
                  <h3 className="card__title">
                    {desk.key === "news" ? "The dispatch" : desk.label}
                  </h3>
                </div>
                {typeof body === "string" && body.trim() ? (
                  <p className="t-md muted">{body}</p>
                ) : (
                  <p className="t-sm dim">This desk did not report on the last run.</p>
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
        </section>
      ) : null}

      {/* ---------- The vitals: honestly absent ---------- */}
      {["equity", "index"].includes(cls) ? (
        <section className="card card--inset" aria-labelledby="vitals-h">
          <div className="card__head">
            <h3 className="card__title" id="vitals-h">The vitals</h3>
            <span className="pill pill--outline">Not connected</span>
          </div>
          <p className="t-sm muted">
            Market cap, P/E, EV/EBITDA and the income statement need a
            fundamentals provider. None is configured, so this desk shows
            nothing rather than an estimate — a made-up multiple is worse than
            a blank one.
          </p>
          <a className="btn btn--ghost btn--sm mt-3" href="/admin">Configure a provider</a>
        </section>
      ) : null}

      {/* ---------- The cadence ---------- */}
      {history.length > 1 ? (
        <section id="cadence" className="card card--flush" aria-labelledby="cadence-h">
          <div className="card__head">
            <h2 className="card__title" id="cadence-h">The cadence</h2>
            <span className="t-2xs dim">{history.length} runs</span>
          </div>
          <div className="table-wrap table-wrap--scroll">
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
        </div>
      </div>
    </>
  );
}
