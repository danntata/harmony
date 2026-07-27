"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { money, pct, price, relTime, signedMoney } from "../../lib/format";

/* Dashboard — the book. Absorbs what were three separate surfaces
   (portfolio, watchlist and the old landing page) because they answered the
   same question from different angles: where does the money stand? */

type Position = {
  id: string; ticker: string; quantity: number; sector: string;
  cost_basis: number | null; price: number | null; value: number;
  day_change_pct: number | null; pnl: number; pnl_pct: number | null; weight_pct: number;
};

type Portfolio = {
  name: string;
  valuation: {
    total_value: number; prev_close_value: number; day_pnl: number;
    day_pnl_pct: number | null; total_cost: number; positions: Position[];
  };
  risk: {
    top_position: { ticker: string; weight_pct: number } | null;
    concentration_warning: boolean; diversification_score: number | null;
    sector_exposure: { sector: string; value: number; weight_pct: number }[];
    sharpe: number | null; sharpe_status: string;
  };
  snapshots: { date: string; value: number }[];
};

type WatchItem = {
  ticker: string; timeframe: string; auto_analyze: boolean;
  added_at: string; last_analyzed: string | null;
  decision: { action?: string; rating?: number } | null;
};

type Performance = {
  closed_total: number; active_total: number; win_rate: number | null;
  outcome_distribution: Record<string, number>;
  by_rating: { rating: number; n: number; win_rate: number }[];
};

function Sparkline({ points }: { points: { date: string; value: number }[] }) {
  if (points.length < 2) {
    return (
      <p className="t-2xs dim mt-2">
        The curve appears after a few daily snapshots.
      </p>
    );
  }
  const vals = points.map((p) => p.value);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;
  const step = 300 / (vals.length - 1);
  const d = vals
    .map((v, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)},${(52 - ((v - min) / span) * 44).toFixed(1)}`)
    .join(" ");
  const up = vals[vals.length - 1] >= vals[0];
  return (
    <svg className="chart mt-3" viewBox="0 0 300 60" role="img" aria-label="Portfolio value over time">
      <path
        className={`chart__line ${up ? "chart__line--gain" : "chart__line--loss"}`}
        d={d}
        fill="none"
      />
      <circle
        className="chart__dot"
        cx={300}
        cy={52 - ((vals[vals.length - 1] - min) / span) * 44}
        r={3}
      />
    </svg>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const [pf, setPf] = useState<Portfolio | null>(null);
  const [watch, setWatch] = useState<WatchItem[] | null>(null);
  const [perf, setPerf] = useState<Performance | null>(null);

  const load = useCallback(() => {
    authFetch("/v1/portfolios").then((r) => (r.ok ? r.json() : null)).then(setPf).catch(() => {});
    authFetch("/v1/watchlist")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setWatch(d.items ?? []))
      .catch(() => setWatch([]));
    authFetch("/v1/performance").then((r) => (r.ok ? r.json() : null)).then(setPerf).catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
    const t = setInterval(load, 30_000);
    return () => clearInterval(t);
  }, [load, router]);

  const v = pf?.valuation;
  const risk = pf?.risk;
  const positions = v?.positions ?? [];
  const unrealised = v ? v.total_value - v.total_cost : null;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">{pf?.name ?? "Demo book"}</p>
          <h1 className="page-head__title mt-1">Portfolio overview</h1>
          <p className="page-head__sub">
            Demo execution only — no live order ever leaves this system.
          </p>
        </div>
        <div className="page-head__actions">
          <a className="btn btn--secondary btn--sm" href="/performance">Performance</a>
          <a className="btn btn--primary btn--sm" href="/journey">Pipeline</a>
        </div>
      </div>

      {/* ---------- Headline ---------- */}
      <section className="grid g-12" aria-label="Book headline">
        <div className="card card--raised col-5">
          <p className="label">Net liquidation value</p>
          {v ? (
            <>
              <p className="stat__value stat__value--hero">{money(v.total_value)}</p>
              <div className="stat__delta mt-2">
                <span className={`pill pill--${v.day_pnl >= 0 ? "gain" : "loss"}`}>
                  {v.day_pnl >= 0 ? "▲" : "▼"} {signedMoney(v.day_pnl)}
                </span>
                {v.day_pnl_pct != null ? (
                  <span className="pill pill--neutral">{pct(v.day_pnl_pct)} today</span>
                ) : null}
              </div>
              <Sparkline points={pf!.snapshots ?? []} />
              {/* The curve spans the snapshot history, not today — without
                  this label a falling line beside a positive day P&L reads
                  as a contradiction rather than two different windows. */}
              {(pf!.snapshots?.length ?? 0) > 1 ? (
                <p className="t-2xs dim">
                  Daily snapshots since {pf!.snapshots[0].date}
                </p>
              ) : null}
            </>
          ) : (
            <div className="empty">
              <p className="empty__title">No book yet</p>
              <p className="empty__body">Execute an idea on the demo book to start a history.</p>
            </div>
          )}
        </div>

        <div className="card col-3">
          <p className="label">Unrealised P&amp;L</p>
          {v ? (
            <>
              <p className={`stat__value stat__value--lg ${(unrealised ?? 0) >= 0 ? "gain" : "loss"}`}>
                {signedMoney(unrealised)}
              </p>
              <p className="t-2xs dim mt-1">against {money(v.total_cost)} cost</p>
              <div className="card__divider" />
              <p className="label">Previous close</p>
              <p className="num t-lg w-600 mt-1">{money(v.prev_close_value)}</p>
            </>
          ) : (
            <p className="t-sm dim mt-2">—</p>
          )}
        </div>

        <div className="card col-4">
          <p className="label">Risk &amp; performance</p>
          <div className="grid g-2 mt-3" style={{ gap: "var(--sp-4)" }}>
            <div className="stat">
              <p className="label">Sharpe</p>
              <p className="stat__value stat__value--sm">{risk?.sharpe ?? "—"}</p>
              {risk && risk.sharpe == null ? (
                <p className="t-2xs dim">{risk.sharpe_status}</p>
              ) : null}
            </div>
            <div className="stat">
              <p className="label">Signal win rate</p>
              <p className="stat__value stat__value--sm">
                {perf?.win_rate != null ? `${perf.win_rate}%` : "—"}
              </p>
              <p className="t-2xs dim">{perf ? `${perf.closed_total} closed` : "—"}</p>
            </div>
          </div>

          {risk?.top_position ? (
            <>
              <div className="card__divider" />
              <div className="meter-row">
                <div className="meter-row__head">
                  <span className="label">Largest position · {risk.top_position.ticker}</span>
                  <span className="mono t-sm">{risk.top_position.weight_pct}%</span>
                </div>
                <div
                  className="meter"
                  role="meter"
                  aria-valuenow={risk.top_position.weight_pct}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label={`${risk.top_position.ticker} share of book`}
                >
                  <div
                    className={`meter__fill ${risk.concentration_warning ? "meter__fill--loss" : ""}`}
                    style={{ ["--fill" as string]: Math.min(1, risk.top_position.weight_pct / 100) }}
                  />
                </div>
              </div>
              {risk.concentration_warning ? (
                <p className="t-2xs mt-2">
                  <span className="pill pill--warn">Concentration</span>{" "}
                  <span className="dim">A single name dominates the book.</span>
                </p>
              ) : null}
            </>
          ) : null}
        </div>
      </section>

      {/* ---------- Positions + allocation ---------- */}
      <section className="grid g-12" aria-labelledby="pos-h">
        <div className="card card--flush col-7">
          <div className="card__head">
            <h2 className="card__title" id="pos-h">Positions</h2>
            <span className="t-2xs dim">{positions.length} open</span>
          </div>
          {positions.length ? (
            <div className="table-wrap table-wrap--scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Instrument</th>
                    <th scope="col" className="tr">Qty</th>
                    <th scope="col" className="tr">Last</th>
                    <th scope="col" className="tr">Value</th>
                    <th scope="col" className="tr">P&amp;L</th>
                    <th scope="col" className="tr">Weight</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.map((p) => (
                    <tr key={p.id}>
                      <td>
                        {/* .table__sub is an inline secondary label in this
                            system ("NVDA  NVIDIA"), so the space is load-bearing. */}
                        <a href={`/research/${p.ticker}`} className="table__sym">{p.ticker}</a>{" "}
                        <span className="table__sub">{p.sector}</span>
                      </td>
                      <td className="num tr">{p.quantity}</td>
                      <td className="num tr">{price(p.price)}</td>
                      <td className="num tr">{money(p.value)}</td>
                      <td className={`num tr ${p.pnl >= 0 ? "gain" : "loss"}`}>
                        {signedMoney(p.pnl)}
                        {p.pnl_pct != null ? (
                          <>{" "}<span className="table__sub">{pct(p.pnl_pct)}</span></>
                        ) : null}
                      </td>
                      <td className="num tr">{p.weight_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty" style={{ padding: "var(--sp-8)" }}>
              <p className="empty__title">No open positions</p>
              <p className="empty__body">
                Approved ideas that pass the gate are executed on the demo book
                and appear here.
              </p>
            </div>
          )}
        </div>

        <div className="card col-5">
          <div className="card__head">
            <h2 className="card__title">Allocation</h2>
          </div>
          {risk?.sector_exposure?.length ? (
            <div className="col gap-4">
              {risk.sector_exposure.map((s) => (
                <div className="meter-row" key={s.sector}>
                  <div className="meter-row__head">
                    <span className="label">{s.sector}</span>
                    <span className="mono t-sm">{s.weight_pct}%</span>
                  </div>
                  <div
                    className="meter"
                    role="meter"
                    aria-valuenow={s.weight_pct}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-label={`${s.sector} allocation`}
                  >
                    <div className="meter__fill" style={{ ["--fill" as string]: s.weight_pct / 100 }} />
                  </div>
                  <p className="t-2xs dim mt-1">{money(s.value)}</p>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty">
              <p className="empty__title">Nothing allocated</p>
              <p className="empty__body">Sector exposure appears once the book holds a position.</p>
            </div>
          )}
        </div>
      </section>

      {/* ---------- Watchlist + signal quality ---------- */}
      <section className="grid g-12" aria-labelledby="watch-h">
        <div className="card card--flush col-7">
          <div className="card__head">
            <h2 className="card__title" id="watch-h">Watchlist</h2>
            <a className="btn btn--ghost btn--sm" href="/journey">Signals</a>
          </div>
          {watch?.length ? (
            <div className="table-wrap table-wrap--scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Instrument</th>
                    <th scope="col">Verdict</th>
                    <th scope="col" className="tr">Timeframe</th>
                    <th scope="col" className="tr">Last analysed</th>
                  </tr>
                </thead>
                <tbody>
                  {watch.map((w) => (
                    <tr key={`${w.ticker}-${w.timeframe}`}>
                      <td>
                        <a href={`/research/${w.ticker}`} className="table__sym">{w.ticker}</a>
                        {w.auto_analyze ? <span className="table__sub">auto</span> : null}
                      </td>
                      <td>
                        {w.decision?.action ? (
                          <span
                            className={`pill pill--${
                              w.decision.action.includes("sell") ? "loss"
                                : w.decision.action.includes("buy") ? "gain" : "neutral"
                            }`}
                          >
                            {w.decision.action.replace("_", " ").toUpperCase()}
                          </span>
                        ) : (
                          <span className="pill pill--outline">Not analysed</span>
                        )}
                      </td>
                      <td className="num tr">{w.timeframe}</td>
                      <td className="num tr">{relTime(w.last_analyzed)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty" style={{ padding: "var(--sp-8)" }}>
              <p className="empty__title">Nothing on the watchlist</p>
              <p className="empty__body">
                Add an instrument to have the desk analyse it on a schedule.
              </p>
            </div>
          )}
        </div>

        <div className="card col-5">
          <div className="card__head">
            <h2 className="card__title">Signal outcomes</h2>
            <a className="btn btn--ghost btn--sm" href="/performance">Detail</a>
          </div>
          {perf ? (
            <>
              <div className="grid g-3" style={{ gap: "var(--sp-3)" }}>
                {(["win", "loss", "neutral"] as const).map((k) => (
                  <div className="stat" key={k}>
                    <p className="label">{k}</p>
                    <p
                      className={`stat__value stat__value--sm ${
                        k === "win" ? "gain" : k === "loss" ? "loss" : ""
                      }`}
                    >
                      {perf.outcome_distribution?.[k] ?? 0}
                    </p>
                  </div>
                ))}
              </div>
              <div className="card__divider" />
              <p className="label mb-2">Win rate by conviction</p>
              <div className="col gap-3">
                {(perf.by_rating ?? []).slice(0, 5).map((r) => (
                  <div className="meter-row" key={r.rating}>
                    <div className="meter-row__head">
                      <span className="label">{r.rating}★ · {r.n} signals</span>
                      <span className="mono t-sm">{r.win_rate}%</span>
                    </div>
                    <div
                      className="meter"
                      role="meter"
                      aria-valuenow={r.win_rate}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-label={`Win rate at ${r.rating} stars`}
                    >
                      <div
                        className="meter__fill meter__fill--gain"
                        style={{ ["--fill" as string]: Math.min(1, r.win_rate / 100) }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="empty">
              <p className="empty__title">No outcomes yet</p>
              <p className="empty__body">Signals are graded once their horizon closes.</p>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
