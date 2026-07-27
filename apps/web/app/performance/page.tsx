"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { pct, relTime } from "../../lib/format";

/* Performance — did the desk's convictions actually pay?

   Absorbs Shadow (imported broker journals) as a tab: both answer the same
   question from different books, ours and yours. */

type Performance = {
  closed_total: number;
  active_total: number;
  win_rate: number | null;
  avg_realized_move_pct: number | null;
  avg_alpha_vs_spy: number | null;
  outcome_distribution: Record<string, number>;
  by_rating: { rating: number; n: number; win_rate: number; avg_alpha: number }[];
  monthly_win_rate: { month: string; n: number; win_rate: number }[];
};

type Journal = {
  id: string; filename: string; broker: string | null; status: string;
  trade_count: number | null; created_at: string;
};

const TABS = ["desk", "shadow"] as const;
type Tab = (typeof TABS)[number];

export default function PerformancePage() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("desk");
  const [perf, setPerf] = useState<Performance | null>(null);
  const [journals, setJournals] = useState<Journal[] | null>(null);

  const load = useCallback(() => {
    authFetch("/v1/performance")
      .then((r) => (r.ok ? r.json() : null))
      .then(setPerf)
      .catch(() => {});
    authFetch("/v1/journals")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setJournals(d.items ?? []))
      .catch(() => setJournals([]));
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  const dist = perf?.outcome_distribution ?? {};
  const graded = (dist.win ?? 0) + (dist.loss ?? 0);

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Workspace</p>
          <h1 className="page-head__title mt-1">Performance</h1>
          <p className="page-head__sub">
            Whether the desk’s convictions paid — and how your own book compares.
          </p>
        </div>
        <div className="page-head__actions">
          <div className="segmented" role="group" aria-label="Book">
            {TABS.map((t) => (
              <button
                key={t}
                type="button"
                className="segmented__btn"
                aria-pressed={tab === t}
                onClick={() => setTab(t)}
              >
                {t === "desk" ? "The desk" : "Your journal"}
              </button>
            ))}
          </div>
        </div>
      </div>

      {tab === "desk" ? (
        perf ? (
          <>
            <section className="grid g-12" aria-label="Headline">
              <div className="card card--raised col-4">
                <p className="label">Win rate</p>
                <p className="stat__value stat__value--hero">
                  {perf.win_rate != null ? `${perf.win_rate}%` : "—"}
                </p>
                <p className="t-2xs dim mt-2">
                  {perf.closed_total} closed · {perf.active_total} live
                </p>
                {graded > 0 ? (
                  <div
                    className="meter mt-3"
                    role="meter"
                    aria-valuenow={dist.win ?? 0}
                    aria-valuemin={0}
                    aria-valuemax={graded}
                    aria-label="Wins as a share of graded signals"
                  >
                    <div
                      className="meter__fill meter__fill--gain"
                      style={{ ["--fill" as string]: (dist.win ?? 0) / graded }}
                    />
                  </div>
                ) : null}
              </div>

              <div className="card col-4">
                <p className="label">Outcomes</p>
                <div className="grid g-3 mt-3" style={{ gap: "var(--sp-3)" }}>
                  {(["win", "loss", "neutral"] as const).map((k) => (
                    <div className="stat" key={k}>
                      <p className="label">{k}</p>
                      <p
                        className={`stat__value stat__value--sm ${
                          k === "win" ? "gain" : k === "loss" ? "loss" : ""
                        }`}
                      >
                        {dist[k] ?? 0}
                      </p>
                    </div>
                  ))}
                </div>
                <p className="t-2xs dim mt-3">
                  Neutral means the horizon closed without hitting either level.
                </p>
              </div>

              <div className="card col-4">
                <p className="label">Against the benchmark</p>
                <p
                  className={`stat__value stat__value--lg mt-2 ${
                    (perf.avg_alpha_vs_spy ?? 0) >= 0 ? "gain" : "loss"
                  }`}
                >
                  {perf.avg_alpha_vs_spy != null ? pct(perf.avg_alpha_vs_spy) : "—"}
                </p>
                <p className="t-2xs dim mt-1">average alpha per closed signal</p>
                <div className="card__divider" />
                <p className="label">Average realised move</p>
                <p className="num t-lg w-600 mt-1">
                  {perf.avg_realized_move_pct != null ? pct(perf.avg_realized_move_pct) : "—"}
                </p>
              </div>
            </section>

            <section className="grid g-12" aria-labelledby="conv-h">
              <div className="card col-6">
                <div className="card__head">
                  <h2 className="card__title" id="conv-h">Does conviction predict?</h2>
                </div>
                {perf.by_rating?.length ? (
                  <div className="col gap-3">
                    {perf.by_rating.map((r) => (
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
                ) : (
                  <div className="empty">
                    <p className="empty__title">Not enough graded signals</p>
                    <p className="empty__body">
                      Conviction tiers need closed outcomes before they mean anything.
                    </p>
                  </div>
                )}
              </div>

              <div className="card card--flush col-6">
                <div className="card__head">
                  <h2 className="card__title">By month</h2>
                </div>
                {perf.monthly_win_rate?.length ? (
                  <div className="table-wrap table-wrap--scroll">
                    <table className="table">
                      <thead>
                        <tr>
                          <th scope="col">Month</th>
                          <th scope="col" className="tr">Signals</th>
                          <th scope="col" className="tr">Win rate</th>
                        </tr>
                      </thead>
                      <tbody>
                        {perf.monthly_win_rate.map((m) => (
                          <tr key={m.month}>
                            <td className="table__sym">{m.month}</td>
                            <td className="num tr">{m.n}</td>
                            <td className="num tr">{m.win_rate}%</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="empty" style={{ padding: "var(--sp-8)" }}>
                    <p className="empty__body">No graded months yet.</p>
                  </div>
                )}
              </div>
            </section>
          </>
        ) : (
          <section className="card">
            <div className="empty">
              <p className="empty__title">No performance yet</p>
              <p className="empty__body">
                Signals are graded when their horizon closes. Come back once the
                first cohort has run its course.
              </p>
            </div>
          </section>
        )
      ) : (
        <section className="card card--flush" aria-labelledby="shadow-h">
          <div className="card__head">
            <h2 className="card__title" id="shadow-h">Imported journals</h2>
            <span className="t-2xs dim">your broker’s book, graded the same way</span>
          </div>
          {journals?.length ? (
            <div className="table-wrap table-wrap--scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">File</th>
                    <th scope="col">Broker</th>
                    <th scope="col">State</th>
                    <th scope="col" className="tr">Trades</th>
                    <th scope="col" className="tr">Uploaded</th>
                  </tr>
                </thead>
                <tbody>
                  {journals.map((j) => (
                    <tr key={j.id}>
                      <td className="table__sym truncate">{j.filename}</td>
                      <td><span className="pill pill--neutral">{j.broker ?? "unknown"}</span></td>
                      <td>
                        <span
                          className={`pill pill--${
                            j.status === "completed" ? "gain"
                              : j.status === "failed" ? "loss" : "outline"
                          }`}
                        >
                          {j.status}
                        </span>
                      </td>
                      <td className="num tr">{j.trade_count ?? "—"}</td>
                      <td className="num tr">{relTime(j.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty" style={{ padding: "var(--sp-8)" }}>
              <p className="empty__title">No journals imported</p>
              <p className="empty__body">
                Upload a broker statement and your own trades are graded on the
                same basis as the desk’s — so the comparison is honest.
              </p>
            </div>
          )}
        </section>
      )}
    </>
  );
}
