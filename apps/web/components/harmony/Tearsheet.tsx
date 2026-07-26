"use client";

import { MONTH_LABELS, cagr, cleanCurve, intensity, monthlyReturns, sharpe } from "../../lib/tearsheet";
import { money, pct } from "../../lib/format";

/* The tearsheet the mockup shows: headline stats, equity against the
   benchmark, and the monthly returns grid. Every figure is derived from the
   backtest's own result — nothing is supplied by this component. */

export type BacktestResult = {
  equity_curve?: unknown;
  spy_curve?: unknown;
  trades?: { ticker: string; move_pct: number; entered: string; exited: string }[];
  total_return_pct?: number | null;
  spy_return_pct?: number | null;
  win_rate?: number | null;
  max_drawdown_pct?: number | null;
  n_trades?: number | null;
};

function Curve({ equity, bench }: { equity: { date: string; value: number }[]; bench: { date: string; value: number }[] }) {
  if (equity.length < 2) return null;
  const all = [...equity.map((p) => p.value), ...bench.map((p) => p.value)];
  const min = Math.min(...all);
  const max = Math.max(...all);
  const span = max - min || 1;
  const path = (pts: { value: number }[]) => {
    const step = 300 / Math.max(1, pts.length - 1);
    return pts
      .map((p, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)},${(56 - ((p.value - min) / span) * 48).toFixed(1)}`)
      .join(" ");
  };
  const up = equity[equity.length - 1].value >= equity[0].value;
  return (
    <svg className="chart mt-3" viewBox="0 0 300 62" role="img" aria-label="Equity curve against the benchmark">
      <line className="chart__grid" x1="0" y1="56" x2="300" y2="56" />
      {bench.length > 1 ? (
        <path className="chart__line chart__line--bench" d={path(bench)} fill="none" />
      ) : null}
      <path
        className={`chart__line ${up ? "chart__line--gain" : "chart__line--loss"}`}
        d={path(equity)}
        fill="none"
      />
    </svg>
  );
}

export default function Tearsheet({
  title,
  result,
  startCapital = 100_000,
}: {
  title: string;
  result: BacktestResult;
  startCapital?: number;
}) {
  const equity = cleanCurve(result.equity_curve);
  const bench = cleanCurve(result.spy_curve);
  const months = monthlyReturns(equity);
  const finalValue = equity.length ? equity[equity.length - 1].value : null;
  const c = cagr(equity);
  const sh = sharpe(equity);

  // Verdict is a reading of the numbers, stated as such — not a recommendation.
  const beatsBench =
    result.total_return_pct != null && result.spy_return_pct != null
      ? result.total_return_pct - result.spy_return_pct
      : null;
  const verdict =
    result.total_return_pct == null ? "No result"
      : result.total_return_pct <= 0 ? "Lost money"
        : beatsBench != null && beatsBench > 0 ? "Beat the benchmark"
          : beatsBench != null ? "Trailed the benchmark"
            : "Made money";

  const years = [...new Set(months.map((m) => m.year))].sort();

  return (
    <>
      <section className="card card--raised" aria-labelledby="tearsheet-h">
        <div className="card__head">
          <div>
            <p className="label label--accent">Tearsheet</p>
            <h2 className="card__title t-lg mt-1" id="tearsheet-h">{title}</h2>
          </div>
          <span
            className={`pill pill--${
              verdict === "Beat the benchmark" ? "gain"
                : verdict === "Lost money" ? "loss"
                  : verdict === "No result" ? "neutral" : "warn"
            }`}
          >
            {verdict}
          </span>
        </div>

        <div className="stat-grid">
          <div className="stat">
            <p className="label">CAGR</p>
            <p className={`stat__value stat__value--sm ${(c ?? 0) >= 0 ? "gain" : "loss"}`}>
              {c != null ? pct(c) : "—"}
            </p>
          </div>
          <div className="stat">
            <p className="label">Sharpe</p>
            <p className="stat__value stat__value--sm">{sh != null ? sh.toFixed(2) : "—"}</p>
          </div>
          <div className="stat">
            <p className="label">Max DD</p>
            <p className="stat__value stat__value--sm loss">
              {result.max_drawdown_pct != null ? `−${result.max_drawdown_pct}%` : "—"}
            </p>
          </div>
          <div className="stat">
            <p className="label">Win rate</p>
            <p className="stat__value stat__value--sm">
              {result.win_rate != null ? `${result.win_rate}%` : "—"}
            </p>
          </div>
          <div className="stat">
            <p className="label">Trades</p>
            <p className="stat__value stat__value--sm">{result.n_trades ?? 0}</p>
          </div>
          <div className="stat">
            <p className="label">Final value</p>
            <p className="stat__value stat__value--sm">
              {finalValue != null ? money(finalValue) : "—"}
            </p>
          </div>
        </div>

        <div className="matte">
          <div className="row row--between row--baseline mt-4">
            <span className="label">
              Equity curve · {money(startCapital)} → {finalValue != null ? money(finalValue) : "?"}
            </span>
            <span className="t-2xs dim">
              {result.total_return_pct != null ? pct(result.total_return_pct) : "—"}
              {result.spy_return_pct != null
                ? ` vs benchmark ${pct(result.spy_return_pct)}` : ""}
            </span>
          </div>
          <Curve equity={equity} bench={bench} />
        </div>
      </section>

      {months.length ? (
        <section className="card card--flush matte" aria-labelledby="months-h">
          <div className="card__head">
            <h2 className="card__title" id="months-h">Monthly returns</h2>
            <span className="t-2xs dim">
              percent · {years[0]} — {years[years.length - 1]}
            </span>
          </div>
          <div className="table-wrap" style={{ padding: "0 var(--sp-4) var(--sp-4)" }}>
            <table className="heatmap" role="table">
              <thead>
                <tr className="heatmap__row" role="row">
                  <th className="heatmap__label" scope="col">
                    <span className="sr-only">Year</span>
                  </th>
                  {MONTH_LABELS.map((m) => (
                    <th className="heatmap__cell heatmap__cell--head" scope="col" key={m}>
                      {m}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {years.map((y) => (
                  <tr className="heatmap__row" role="row" key={y}>
                    <th className="heatmap__label" scope="row">{y}</th>
                    {MONTH_LABELS.map((_, mi) => {
                      const cell = months.find((m) => m.year === y && m.month === mi);
                      if (!cell) {
                        return (
                          <td
                            className="heatmap__cell heatmap__cell--empty"
                            key={mi}
                            aria-label="no data"
                          />
                        );
                      }
                      return (
                        <td
                          className="heatmap__cell"
                          data-v={intensity(cell.pct)}
                          key={mi}
                          title={`${MONTH_LABELS[mi]} ${y}: ${cell.pct.toFixed(2)}%`}
                        >
                          {cell.pct.toFixed(1)}
                        </td>
                      );
                    })}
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
