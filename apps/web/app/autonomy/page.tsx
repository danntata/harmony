"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { money } from "../../lib/format";

/* Autonomy — what the desk is allowed to do without asking.

   The kill switch is the most consequential control in the product, so it is
   the first thing on the page and it states the current position in words,
   not only in colour. */

type Status = {
  enabled: boolean;
  halted: boolean;
  halted_at: string | null;
  broker: string;
  account_ref: string | null;
  mandate: Record<string, unknown>;
  capacity: {
    trades_today: number;
    max_trades_per_day: number | null;
    open_exposure_usd: number | null;
    max_total_exposure_usd: number | null;
  };
};

type Cohort = {
  id: string; instrument: string; timeframe: string; enabled: boolean;
  max_auto_per_day: number | null; risk_pct: number | null;
  window_start_h: number | null; window_end_h: number | null;
  track_record: Record<string, unknown> | null;
  eligible: boolean; gate_denial: string | null;
};

export default function AutonomyPage() {
  const router = useRouter();
  const [status, setStatus] = useState<Status | null>(null);
  const [cohorts, setCohorts] = useState<Cohort[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    authFetch("/v1/execution/status")
      .then((r) => (r.ok ? r.json() : null))
      .then(setStatus)
      .catch(() => {});
    authFetch("/v1/automation/cohorts")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setCohorts(d.items ?? []))
      .catch(() => setCohorts([]));
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
    const t = setInterval(load, 30_000);
    return () => clearInterval(t);
  }, [load, router]);

  async function toggleHalt() {
    if (!status) return;
    const halting = !status.halted;
    if (halting && !window.confirm(
      "Halt all automated demo execution?\n\nNothing further will be placed until you resume.",
    )) return;
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(
        `/v1/execution/${halting ? "halt" : "resume"}`, { method: "POST" },
      );
      if (!res.ok) throw new Error(`The switch did not move (${res.status}).`);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  const cap = status?.capacity;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Pipeline</p>
          <h1 className="page-head__title mt-1">Autonomy</h1>
          <p className="page-head__sub">
            What the desk may do on its own. Demo execution only — no live order
            ever leaves this system.
          </p>
        </div>
      </div>

      {/* ---------- Kill switch ---------- */}
      <section
        className={`card card--raised ${status?.halted ? "" : "card--accent"}`}
        aria-labelledby="switch-h"
      >
        <div className="card__head">
          <div>
            <p className="label">Automated execution</p>
            <h2 className="card__title mt-1" id="switch-h">
              {!status
                ? "…"
                : status.halted
                  ? "Halted — nothing will be placed"
                  : status.enabled
                    ? "Running — the desk may place demo orders"
                    : "Disabled in configuration"}
            </h2>
          </div>
          {status ? (
            <span className={`pill pill--${status.halted ? "loss" : status.enabled ? "gain" : "neutral"}`}>
              {status.halted ? "Halted" : status.enabled ? "Live" : "Off"}
            </span>
          ) : null}
        </div>

        {status ? (
          <>
            <div className="grid g-auto-sm gap-4 mt-3">
              <div className="stat">
                <p className="label">Broker</p>
                <p className="num t-lg w-600 mt-1">{status.broker}</p>
              </div>
              <div className="stat">
                <p className="label">Trades today</p>
                <p className="num t-lg w-600 mt-1">
                  {cap?.trades_today ?? 0}
                  {cap?.max_trades_per_day != null ? ` / ${cap.max_trades_per_day}` : ""}
                </p>
              </div>
              <div className="stat">
                <p className="label">Open exposure</p>
                <p className="num t-lg w-600 mt-1">
                  {cap?.open_exposure_usd != null ? money(cap.open_exposure_usd) : "—"}
                </p>
              </div>
              <div className="stat">
                <p className="label">Exposure cap</p>
                <p className="num t-lg w-600 mt-1">
                  {cap?.max_total_exposure_usd != null
                    ? money(cap.max_total_exposure_usd)
                    : "not set"}
                </p>
              </div>
            </div>

            <div className="row gap-2 mt-4 row--wrap">
              <button
                type="button"
                className={`btn btn--sm ${status.halted ? "btn--success" : "btn--danger"}`}
                onClick={toggleHalt}
                disabled={busy}
              >
                {busy ? "Working…" : status.halted ? "Resume execution" : "Halt everything"}
              </button>
              <a className="btn btn--ghost btn--sm" href="/admin">Execution settings</a>
            </div>

            {status.halted && status.halted_at ? (
              <p className="t-2xs dim mt-3">Halted at {status.halted_at}.</p>
            ) : null}
            {error ? (
              <p className="t-sm mt-3">
                <span className="pill pill--loss">Failed</span>{" "}
                <span className="muted">{error}</span>
              </p>
            ) : null}
          </>
        ) : null}
      </section>

      {/* ---------- Cohorts ---------- */}
      <section className="card card--flush" aria-labelledby="cohorts-h">
        <div className="card__head">
          <h2 className="card__title" id="cohorts-h">Automation cohorts</h2>
          <span className="t-2xs dim">
            an instrument and timeframe the desk may trade unattended
          </span>
        </div>

        {cohorts?.length ? (
          <div className="table-wrap table-wrap--scroll">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Cohort</th>
                  <th scope="col">State</th>
                  <th scope="col">Why not</th>
                  <th scope="col" className="tr">Risk</th>
                  <th scope="col" className="tr">Window</th>
                  <th scope="col" className="tr">Cap/day</th>
                </tr>
              </thead>
              <tbody>
                {cohorts.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <a href={`/research/${c.instrument}`} className="table__sym">
                        {c.instrument}
                      </a>{" "}
                      <span className="table__sub">{c.timeframe}</span>
                    </td>
                    <td>
                      {!c.enabled ? (
                        <span className="pill pill--neutral">Off</span>
                      ) : c.eligible ? (
                        <span className="pill pill--gain">Eligible</span>
                      ) : (
                        <span className="pill pill--warn">Gated</span>
                      )}
                    </td>
                    <td className="t-xs dim truncate" style={{ maxWidth: "16rem" }}>
                      {c.enabled && !c.eligible ? (c.gate_denial ?? "gate not met") : "—"}
                    </td>
                    <td className="num tr">{c.risk_pct != null ? `${c.risk_pct}%` : "—"}</td>
                    <td className="num tr">
                      {c.window_start_h != null && c.window_end_h != null
                        ? `${c.window_start_h}–${c.window_end_h}h`
                        : "any"}
                    </td>
                    <td className="num tr">{c.max_auto_per_day ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty" style={{ padding: "var(--sp-8)" }}>
            <p className="empty__title">No cohorts configured</p>
            <p className="empty__body">
              A cohort names one instrument and timeframe the desk may trade
              unattended, subject to its track record and your caps. Until one
              exists, every idea waits for you.
            </p>
          </div>
        )}
      </section>
    </>
  );
}
