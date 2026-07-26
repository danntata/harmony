"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { authFetch, getToken } from "../../../lib/auth";
import { pct, price, relTime } from "../../../lib/format";

/* Validation — the quant desk's independent second opinion on one signal.

   This is the surface the Journey drawer opens, so it has to read well small.
   The pending state self-refreshes; a failed or unavailable validation says
   plainly why, because "no number" and "the run failed" are different facts. */

type Validation = {
  signal: {
    id: string; ticker: string; asset_class?: string; timeframe?: string;
    direction: string; rating: number; confidence: number | null;
    entry_low: number | null; entry_high: number | null;
    stop_loss: number | null; take_profit: number | null;
    reasoning?: string; analysis_id: string;
  };
  status: string;
  attempts: number;
  error: string | null;
  vt_run_id: string | null;
  cache_hit: boolean;
  validated_against_at: string | null;
  metrics: {
    win_rate: number | null; expectancy: number | null;
    max_drawdown_pct: number | null; mc_confidence: number | null;
    benchmark_excess: number | null;
  };
  walk_forward: Record<string, unknown> | null;
  conviction_score: number | null;
  conviction_components: Record<string, number>;
  formula_version: string | null;
  equity_curve: unknown;
  trade_log: unknown;
  created_at: string;
  completed_at: string | null;
};

function toSeries(raw: unknown): number[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .map((p) =>
      typeof p === "number" ? p
        : p && typeof p === "object" ? Number((p as Record<string, unknown>).equity ?? (p as Record<string, unknown>).value)
          : NaN,
    )
    .filter((n) => Number.isFinite(n));
}

function EquityChart({ points }: { points: number[] }) {
  if (points.length < 2) return null;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min || 1;
  const step = 300 / (points.length - 1);
  const d = points
    .map((v, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)},${(52 - ((v - min) / span) * 44).toFixed(1)}`)
    .join(" ");
  const up = points[points.length - 1] >= points[0];
  return (
    <svg className="chart mt-3" viewBox="0 0 300 60" role="img" aria-label="Backtest equity curve">
      <path className={`chart__line ${up ? "chart__line--gain" : "chart__line--loss"}`} d={d} fill="none" />
    </svg>
  );
}

const STATUS: Record<string, { tone: string; label: string; blurb: string }> = {
  validated: { tone: "gain", label: "Validated", blurb: "The setup was backtested on its own history." },
  complete: { tone: "gain", label: "Complete", blurb: "The quant desk returned a result." },
  completed: { tone: "gain", label: "Complete", blurb: "The quant desk returned a result." },
  pending: { tone: "outline", label: "Queued", blurb: "Waiting for the quant desk. This page refreshes itself." },
  running: { tone: "accent", label: "Running", blurb: "The backtest is in flight." },
  failed: { tone: "loss", label: "Failed", blurb: "The backtest could not complete." },
  unavailable: { tone: "warn", label: "Unavailable", blurb: "No backtest was run for this signal." },
};

export default function ValidationPage() {
  const { signalId } = useParams<{ signalId: string }>();
  const router = useRouter();
  const [v, setV] = useState<Validation | null>(null);
  const [notFound, setNotFound] = useState(false);

  const load = useCallback(() => {
    authFetch(`/v1/ideas/${signalId}/validation`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setV)
      .catch(() => setNotFound(true));
  }, [signalId]);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  useEffect(() => {
    if (v?.status !== "pending" && v?.status !== "running") return;
    const t = setInterval(load, 10_000);
    return () => clearInterval(t);
  }, [v?.status, load]);

  const equity = useMemo(() => toSeries(v?.equity_curve), [v?.equity_curve]);

  if (notFound) {
    return (
      <section className="card">
        <div className="empty">
          <p className="empty__title">No validation for this signal</p>
          <p className="empty__body">
            Watch-only signals are never sent to the quant desk — there is no
            executable setup to backtest.
          </p>
          <a className="btn btn--secondary btn--sm mt-4" href="/journey">Back to the pipeline</a>
        </div>
      </section>
    );
  }

  if (!v) return <p className="dim">Loading the quant desk’s verdict…</p>;

  const s = v.signal;
  const st = STATUS[v.status] ?? { tone: "neutral", label: v.status, blurb: "" };
  const m = v.metrics;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">
            <a href="/journey">Pipeline</a> · quant desk
          </p>
          <h1 className="page-head__title mt-1">
            {s.ticker}{" "}
            <span className="t-lg dim">{s.timeframe} · {s.direction}</span>
          </h1>
          <p className="page-head__sub">{st.blurb}</p>
        </div>
        <div className="page-head__actions">
          <span className={`pill pill--${st.tone}`}>{st.label}</span>
          {v.cache_hit ? <span className="pill pill--neutral">Cached</span> : null}
          <a className="btn btn--secondary btn--sm" href={`/command-center/${s.analysis_id}`}>
            The reasoning
          </a>
        </div>
      </div>

      {/* ---------- Conviction ---------- */}
      <section className="grid g-12" aria-labelledby="conv-h">
        <div className="card card--raised card--accent col-5">
          <p className="label label--accent">Composite conviction</p>
          <h2 className="sr-only" id="conv-h">Composite conviction</h2>
          <p className="stat__value stat__value--hero">
            {v.conviction_score != null ? (v.conviction_score * 10).toFixed(1) : "—"}
            {v.conviction_score != null ? <span className="stat__sup"> / 10</span> : null}
          </p>
          {v.conviction_score != null ? (
            <div
              className="meter mt-3"
              role="meter"
              aria-valuenow={Math.round(v.conviction_score * 100)}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Composite conviction"
            >
              <div className="meter__fill" style={{ ["--fill" as string]: v.conviction_score }} />
            </div>
          ) : (
            <p className="t-sm dim mt-2">
              No score — the quant desk has not returned a usable result.
            </p>
          )}

          {Object.keys(v.conviction_components ?? {}).length ? (
            <>
              <div className="card__divider" />
              <p className="label mb-2">What it is made of</p>
              <div className="col gap-3">
                {Object.entries(v.conviction_components).map(([k, val]) => (
                  <div className="meter-row" key={k}>
                    <div className="meter-row__head">
                      <span className="label">{k.replace(/_/g, " ")}</span>
                      <span className="mono t-sm">{Number(val).toFixed(2)}</span>
                    </div>
                    <div
                      className="meter"
                      role="meter"
                      aria-valuenow={Number(val)}
                      aria-valuemin={0}
                      aria-valuemax={1}
                      aria-label={k}
                    >
                      <div
                        className="meter__fill"
                        style={{ ["--fill" as string]: Math.max(0, Math.min(1, Number(val))) }}
                      />
                    </div>
                  </div>
                ))}
              </div>
              {v.formula_version ? (
                <p className="t-2xs dim mt-3">
                  Components are stored, so this score stays reproducible after a
                  formula change (v{v.formula_version}).
                </p>
              ) : null}
            </>
          ) : null}
        </div>

        {/* Metrics */}
        <div className="card col-7">
          <div className="card__head">
            <h2 className="card__title">The backtest</h2>
            {v.validated_against_at ? (
              <span className="t-2xs dim">against data to {relTime(v.validated_against_at)}</span>
            ) : null}
          </div>

          {Object.values(m).every((x) => x == null) ? (
            <div className="empty">
              <p className="empty__title">
                {v.status === "failed" ? "The backtest failed" : "No metrics"}
              </p>
              <p className="empty__body">
                {v.error
                  ? v.error
                  : v.status === "unavailable"
                    ? "This signal was not sent to the quant desk — usually the tenant's daily validation quota."
                    : "Nothing has been returned yet."}
              </p>
              {v.attempts > 1 ? (
                <p className="t-2xs dim mt-2">{v.attempts} attempts.</p>
              ) : null}
            </div>
          ) : (
            <>
              <div className="grid g-auto-sm gap-4">
                <div className="stat">
                  <p className="label">Win rate</p>
                  <p className="stat__value stat__value--sm">
                    {m.win_rate != null ? `${Math.round(m.win_rate * 100)}%` : "—"}
                  </p>
                </div>
                <div className="stat">
                  <p className="label">Expectancy</p>
                  <p className={`stat__value stat__value--sm ${(m.expectancy ?? 0) >= 0 ? "gain" : "loss"}`}>
                    {m.expectancy != null ? m.expectancy.toFixed(2) : "—"}
                  </p>
                </div>
                <div className="stat">
                  <p className="label">Max drawdown</p>
                  <p className="stat__value stat__value--sm loss">
                    {m.max_drawdown_pct != null ? pct(m.max_drawdown_pct) : "—"}
                  </p>
                </div>
                <div className="stat">
                  <p className="label">Monte-Carlo</p>
                  <p className="stat__value stat__value--sm">
                    {m.mc_confidence != null ? `${Math.round(m.mc_confidence * 100)}%` : "—"}
                  </p>
                </div>
                <div className="stat">
                  <p className="label">Vs benchmark</p>
                  <p className={`stat__value stat__value--sm ${(m.benchmark_excess ?? 0) >= 0 ? "gain" : "loss"}`}>
                    {m.benchmark_excess != null ? pct(m.benchmark_excess) : "—"}
                  </p>
                </div>
              </div>
              {equity.length > 1 ? (
                <div className="matte">
                  <EquityChart points={equity} />
                  <p className="t-2xs dim">Equity curve of this exact setup.</p>
                </div>
              ) : null}
            </>
          )}
        </div>
      </section>

      {/* ---------- The setup under test ---------- */}
      <section className="card card--inset" aria-labelledby="setup-h">
        <div className="card__head">
          <h2 className="card__title" id="setup-h">The setup under test</h2>
          <span className="pill pill--neutral">Rating {s.rating}/5</span>
        </div>
        <dl className="dl">
          <div className="dl__row">
            <dt>Entry</dt>
            <dd className="num">
              {price(s.entry_low, s.asset_class)}
              {s.entry_high != null && s.entry_high !== s.entry_low
                ? ` – ${price(s.entry_high, s.asset_class)}` : ""}
            </dd>
          </div>
          <div className="dl__row">
            <dt>Stop</dt>
            <dd className="num">{price(s.stop_loss, s.asset_class)}</dd>
          </div>
          <div className="dl__row">
            <dt>Target</dt>
            <dd className="num">{price(s.take_profit, s.asset_class)}</dd>
          </div>
          <div className="dl__row">
            <dt>Model confidence</dt>
            <dd className="num">
              {s.confidence != null ? `${Math.round(s.confidence * 100)}%` : "—"}
            </dd>
          </div>
        </dl>
        {s.reasoning ? <p className="t-sm muted mt-3">{s.reasoning}</p> : null}
      </section>
    </>
  );
}
