"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { authFetch, getToken } from "../../../lib/auth";
import { relTime } from "../../../lib/format";

/* SIH-C Mission Control — the strategy-first workflow, end to end.

   The cheap scan (Tier 1) hands its top matches to the expensive multi-agent
   debate (Tier 2). One story, five stages, rendered as the same chain the
   Command Center uses so the two pipelines read alike. */

type Match = {
  ticker: string; asset_class: string; score: number;
  reasons: string[]; at_levels: string[];
};

type Escalation = {
  ticker: string; analysis_id: string; status: string;
  rating: number | null; action: string | null;
  signal_id: string | null; direction: string | null;
  conviction_score: number | null; validation_status: string | null;
};

type Scan = {
  id: string; spec_title: string; status: string;
  progress_done: number; progress_total: number; top_k: number;
  results: Match[] | null; error: string | null;
  escalations: Escalation[];
  created_at?: string;
};

const STAGES = [
  "Understanding strategy", "Scanning markets", "Top matches",
  "Running debate", "Recommendation",
] as const;

function stageState(scan: Scan): Record<string, "done" | "active" | "pending"> {
  const esc = scan.escalations ?? [];
  const debated = esc.length > 0;
  const allDone = debated && esc.every((e) => e.status === "completed" || e.status === "failed");
  return {
    "Understanding strategy": "done",
    "Scanning markets": scan.status === "completed" ? "done"
      : scan.status === "running" ? "active" : "pending",
    "Top matches": scan.status === "completed" ? "done" : "pending",
    "Running debate": allDone ? "done" : debated ? "active" : "pending",
    "Recommendation": allDone ? "done" : "pending",
  };
}

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD",
  sell: "SELL", strong_sell: "STRONG SELL",
};

export default function MissionControl() {
  const { scanId } = useParams<{ scanId: string }>();
  const router = useRouter();
  const [scan, setScan] = useState<Scan | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [escalating, setEscalating] = useState(false);

  const load = useCallback(() => {
    authFetch(`/v1/scans/${scanId}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setScan)
      .catch(() => setNotFound(true));
  }, [scanId]);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  // Keep polling while anything is still moving.
  useEffect(() => {
    if (!scan) return;
    const live =
      scan.status === "running" || scan.status === "queued" ||
      (scan.escalations ?? []).some((e) => e.status === "queued" || e.status === "running");
    if (!live) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [scan, load]);

  async function escalate() {
    setEscalating(true);
    await authFetch(`/v1/scans/${scanId}/escalate`, { method: "POST" }).catch(() => {});
    setEscalating(false);
    load();
  }

  if (notFound) {
    return (
      <section className="card">
        <div className="empty">
          <p className="empty__title">Scan not found</p>
          <p className="empty__body">It may have been removed, or belongs to another workspace.</p>
          <a className="btn btn--secondary btn--sm mt-4" href="/strategy-hub">Strategy Studio</a>
        </div>
      </section>
    );
  }

  if (!scan) return <p className="dim">Loading the scan…</p>;

  const states = stageState(scan);
  const matches = scan.results ?? [];
  const esc = scan.escalations ?? [];
  const escByTicker = Object.fromEntries(esc.map((e) => [e.ticker, e]));
  const canEscalate = scan.status === "completed" && esc.length === 0;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">
            <a href="/strategy-hub">Strategy Studio</a> · scan
          </p>
          <h1 className="page-head__title mt-1">{scan.spec_title || "Strategy scan"}</h1>
          <p className="page-head__sub">
            A cheap scan ranks the universe by fit; the top {scan.top_k} go to
            the full multi-agent debate.
          </p>
        </div>
        <div className="page-head__actions">
          {scan.status === "running" ? (
            <span className="live">
              {scan.progress_done}/{scan.progress_total}
            </span>
          ) : (
            <span className={`pill pill--${scan.status === "completed" ? "gain" : scan.status === "failed" ? "loss" : "outline"}`}>
              {scan.status}
            </span>
          )}
        </div>
      </div>

      {scan.error ? (
        <section className="card card--inset">
          <p className="label">The scan failed</p>
          <p className="t-md muted mt-2">{scan.error}</p>
        </section>
      ) : null}

      {/* ---------- The five stages ---------- */}
      <section className="card" aria-labelledby="stages-h">
        <div className="card__head">
          <h2 className="card__title" id="stages-h">Where it stands</h2>
        </div>
        <div className="chain">
          {STAGES.map((label) => {
            const st = states[label];
            return (
              <div className="chain__step" key={label}>
                <span
                  className={`chain__dot ${
                    st === "done" ? "chain__dot--done" : st === "active" ? "chain__dot--active" : ""
                  }`}
                  aria-hidden="true"
                />
                <div className="chain__body">
                  <p className="chain__meta">
                    {label}
                    {st === "active" ? (
                      <span className="thinking" aria-label="Working">
                        <span /><span /><span />
                      </span>
                    ) : null}
                  </p>
                </div>
              </div>
            );
          })}
        </div>

        {canEscalate ? (
          <button
            type="button"
            className="btn btn--primary btn--sm mt-4"
            onClick={escalate}
            disabled={escalating}
          >
            {escalating ? "Escalating…" : `Run the debate on the top ${scan.top_k} →`}
          </button>
        ) : null}
      </section>

      {/* ---------- Matches ---------- */}
      <section className="card card--flush" aria-labelledby="matches-h">
        <div className="card__head">
          <h2 className="card__title" id="matches-h">Ranked matches</h2>
          <span className="t-2xs dim">{matches.length} scored</span>
        </div>

        {matches.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Instrument</th>
                  <th scope="col" className="tr">Fit</th>
                  <th scope="col">Why</th>
                  <th scope="col">Debate</th>
                </tr>
              </thead>
              <tbody>
                {matches.slice(0, 20).map((m, i) => {
                  const e = escByTicker[m.ticker];
                  const isTop = i < scan.top_k;
                  return (
                    <tr key={m.ticker}>
                      <td>
                        <a href={`/research/${m.ticker}`} className="table__sym">{m.ticker}</a>{" "}
                        <span className="table__sub">{m.asset_class}</span>
                        {isTop && !e ? (
                          <span className="table__sub"> · top {scan.top_k}</span>
                        ) : null}
                      </td>
                      <td className="num tr">{Math.round(m.score * 100)}%</td>
                      <td className="t-xs dim truncate" style={{ maxWidth: "18rem" }}>
                        {(m.reasons ?? []).slice(0, 2).join("; ") || "—"}
                      </td>
                      <td>
                        {!e ? (
                          <span className="t-2xs dim">—</span>
                        ) : e.status !== "completed" ? (
                          <span className="live">{e.status}</span>
                        ) : (
                          <span className="row gap-2 row--wrap">
                            <span
                              className={`pill pill--${
                                (e.action ?? "").includes("buy") ? "gain"
                                  : (e.action ?? "").includes("sell") ? "loss" : "neutral"
                              }`}
                            >
                              {ACTION_LABEL[String(e.action)] ?? "—"}
                            </span>
                            {e.conviction_score != null ? (
                              <span className="pill pill--accent">
                                {(e.conviction_score * 10).toFixed(1)}
                              </span>
                            ) : null}
                            {e.signal_id ? (
                              <a className="t-2xs" href={`/validation/${e.signal_id}`}>verdict</a>
                            ) : null}
                            <a className="t-2xs" href={`/journey?symbol=${m.ticker}`}>journey</a>
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty" style={{ padding: "var(--sp-8)" }}>
            <p className="empty__title">
              {scan.status === "running" ? "Scanning…" : "No matches"}
            </p>
            <p className="empty__body">
              {scan.status === "running"
                ? `Scored ${scan.progress_done} of ${scan.progress_total} instruments so far.`
                : "Nothing in the universe fitted this strategy well enough to rank."}
            </p>
          </div>
        )}
      </section>
    </>
  );
}
