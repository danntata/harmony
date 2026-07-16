"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Disclaimer from "../../components/Disclaimer";
import { authFetch, getToken } from "../../lib/auth";

/** VT-C autonomy dashboard: per-cohort gate progress, auto vs manual paper
 *  performance, and the joined audit trail — every automated trade traceable
 *  back to the debate that produced it. */

type Cohort = {
  id: string; instrument: string; timeframe: string; enabled: boolean;
  max_auto_per_day: number; risk_pct: number;
  window_start_h: number | null; window_end_h: number | null;
  track_record: { trades: number; win_rate: number | null; expectancy: number | null;
                  realized_pnl: number; max_drawdown_usd: number };
  eligible: boolean; gate_denial: string | null;
};

type AuditRow = {
  order_id: string; auto: boolean; instrument: string; direction: string;
  units: number; status: string; fill_price: number | null;
  signal_id: string | null; analysis_id: string | null;
  timeframe: string | null; position_status: string | null;
  realized_pnl: number | null; created_at: string;
};

function Pnl({ v }: { v: number | null }) {
  if (v == null) return <span style={{ color: "var(--ink-3)" }}>—</span>;
  return (
    <span style={{ color: v >= 0 ? "var(--gain)" : "var(--loss)" }}>
      {v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)}
    </span>
  );
}

function cohortSummary(rows: AuditRow[]) {
  const closed = rows.filter((r) => r.realized_pnl != null);
  const wins = closed.filter((r) => (r.realized_pnl ?? 0) > 0).length;
  const pnl = closed.reduce((a, r) => a + (r.realized_pnl ?? 0), 0);
  return {
    orders: rows.length,
    closed: closed.length,
    winRate: closed.length ? Math.round((wins / closed.length) * 100) : null,
    pnl: closed.length ? pnl : null,
  };
}

export default function AutonomyPage() {
  const router = useRouter();
  const [data, setData] = useState<{
    items: Cohort[];
    thresholds: Record<string, number>;
    execution_enabled: boolean; halted: boolean;
  } | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [form, setForm] = useState({ instrument: "", timeframe: "1d" });

  const load = useCallback(() => {
    authFetch("/v1/automation/cohorts").then((r) => r.json()).then(setData).catch(() => {});
    authFetch("/v1/automation/audit").then((r) => r.json()).then((d) => setAudit(d.items ?? [])).catch(() => {});
    authFetch("/v1/auth/me").then((r) => r.json())
      .then((me) => setIsAdmin(["admin", "super_admin"].includes(me.role))).catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  async function toggle(c: Cohort) {
    setError(null);
    const res = await authFetch("/v1/automation/cohorts", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        instrument: c.instrument, timeframe: c.timeframe, enabled: !c.enabled,
        max_auto_per_day: c.max_auto_per_day, risk_pct: c.risk_pct,
        window_start_h: c.window_start_h, window_end_h: c.window_end_h,
      }),
    });
    if (!res.ok) {
      const body = await res.json();
      setError(typeof body.detail === "string" ? body.detail : "cannot update cohort");
    }
    load();
  }

  async function addCohort(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await authFetch("/v1/automation/cohorts", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instrument: form.instrument, timeframe: form.timeframe, enabled: false }),
    });
    if (!res.ok) {
      const body = await res.json();
      setError(typeof body.detail === "string" ? body.detail : "cannot add cohort");
    } else {
      setForm({ instrument: "", timeframe: "1d" });
    }
    load();
  }

  const autoRows = useMemo(() => audit.filter((r) => r.auto), [audit]);
  const manualRows = useMemo(() => audit.filter((r) => !r.auto), [audit]);
  const autoSum = cohortSummary(autoRows);
  const manualSum = cohortSummary(manualRows);

  if (!data) return <div className="glass p-8 text-sm" style={{ color: "var(--ink-3)" }}>Loading…</div>;
  const t = data.thresholds;

  return (
    <div className="flex flex-col gap-4">
      <div className="glass flex flex-wrap items-center gap-3 px-5 py-3">
        <h1 className="font-display text-2xl">Autonomy</h1>
        <span className="rounded-full px-2 py-0.5 text-[10px] font-bold tracking-wider"
              style={{ color: "var(--steel)", background: "color-mix(in srgb, var(--steel) 14%, transparent)" }}>
          SCHEDULED PAPER EXECUTION — NO REAL MONEY
        </span>
        {data.halted && (
          <span className="rounded-full px-2 py-0.5 text-[10px] font-bold" style={{ color: "var(--loss)" }}>
            ⛔ KILL SWITCH ENGAGED
          </span>
        )}
        <span className="ml-auto text-xs" style={{ color: "var(--ink-3)" }}>
          gate: ≥{t.min_closed_trades} trades · positive expectancy · DD ≤ ${t.max_drawdown_usd}
        </span>
      </div>

      {error && (
        <div className="glass px-5 py-2 text-sm" style={{ color: "var(--loss)" }}>{error}</div>
      )}

      {/* auto vs manual, side by side */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {[["Automated", autoSum], ["Manual", manualSum]].map(([label, s]) => (
          <div key={label as string} className="glass flex flex-col gap-1 p-4">
            <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>
              {label as string} paper execution
            </span>
            <div className="flex flex-wrap gap-5 font-mono text-sm">
              <span>orders <b>{(s as ReturnType<typeof cohortSummary>).orders}</b></span>
              <span>closed <b>{(s as ReturnType<typeof cohortSummary>).closed}</b></span>
              <span>win rate <b>{(s as ReturnType<typeof cohortSummary>).winRate ?? "—"}{(s as ReturnType<typeof cohortSummary>).winRate != null ? "%" : ""}</b></span>
              <span>P&L <Pnl v={(s as ReturnType<typeof cohortSummary>).pnl} /></span>
            </div>
          </div>
        ))}
      </div>

      {/* cohorts + gate progress */}
      <div className="glass flex flex-col gap-3 p-5">
        <h2 className="text-sm font-semibold">Cohorts</h2>
        {data.items.length === 0 && (
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>
            No cohorts yet. A cohort is one (instrument, timeframe) pair that must
            earn automation with ≥{t.min_closed_trades} closed paper trades and a
            positive track record.
          </p>
        )}
        {data.items.map((c) => {
          const progress = Math.min(1, c.track_record.trades / t.min_closed_trades);
          return (
            <div key={c.id} className="flex flex-col gap-1 rounded-xl p-3"
                 style={{ background: "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-mono font-bold">{c.instrument}</span>
                <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>{c.timeframe}</span>
                <span className="text-[10px] font-bold tracking-wider"
                      style={{ color: c.eligible ? "var(--gain)" : "var(--ink-3)" }}>
                  {c.eligible ? "ELIGIBLE" : "BELOW GATE"}
                </span>
                {c.enabled && (
                  <span className="text-[10px] font-bold tracking-wider" style={{ color: "var(--gold)" }}>
                    AUTO ON · {c.max_auto_per_day}/day · {c.risk_pct}% risk
                  </span>
                )}
                {isAdmin && (
                  <button type="button" onClick={() => toggle(c)}
                    className="ml-auto rounded-lg px-3 py-1 text-xs font-semibold"
                    style={c.enabled
                      ? { background: "color-mix(in srgb, var(--loss) 18%, transparent)", color: "var(--loss)" }
                      : { background: "var(--steel)", color: "var(--ground)" }}>
                    {c.enabled ? "Halt cohort" : "Enable automation"}
                  </button>
                )}
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded" style={{ background: "var(--border)" }}>
                <div className="h-full rounded" style={{
                  width: `${progress * 100}%`,
                  background: c.eligible ? "var(--gain)" : "var(--steel)",
                }} />
              </div>
              <div className="flex flex-wrap gap-4 font-mono text-xs" style={{ color: "var(--ink-2)" }}>
                <span>{c.track_record.trades}/{t.min_closed_trades} trades</span>
                <span>win {c.track_record.win_rate != null ? `${Math.round(c.track_record.win_rate * 100)}%` : "—"}</span>
                <span>expectancy {c.track_record.expectancy ?? "—"}</span>
                <span>max DD ${c.track_record.max_drawdown_usd}</span>
                {c.gate_denial && <span style={{ color: "var(--ink-3)" }}>{c.gate_denial}</span>}
              </div>
            </div>
          );
        })}
        {isAdmin && (
          <form onSubmit={addCohort} className="flex flex-wrap items-center gap-2">
            <input value={form.instrument} required placeholder="Instrument (e.g. XAUUSD)"
              onChange={(e) => setForm({ ...form, instrument: e.target.value.toUpperCase() })}
              className="glass px-3 py-1.5 font-mono text-sm outline-none" />
            <select value={form.timeframe}
              onChange={(e) => setForm({ ...form, timeframe: e.target.value })}
              className="glass px-3 py-1.5 text-sm outline-none">
              {["15m", "1h", "4h", "1d"].map((tf) => <option key={tf}>{tf}</option>)}
            </select>
            <button type="submit" className="rounded-xl px-4 py-1.5 text-sm font-semibold"
              style={{ background: "var(--steel)", color: "var(--ground)" }}>
              Track cohort
            </button>
          </form>
        )}
      </div>

      {/* joined audit trail */}
      <div className="glass overflow-x-auto p-5">
        <h2 className="mb-2 text-sm font-semibold">Execution audit trail</h2>
        <table className="w-full text-xs">
          <thead>
            <tr style={{ color: "var(--ink-3)" }}>
              {["when", "mode", "instrument", "side", "units", "fill", "outcome", "P&L", "trace"].map((h) => (
                <th key={h} className="pb-1 pr-4 text-left font-normal uppercase tracking-wider text-[9px]">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="font-mono">
            {audit.slice(0, 50).map((r) => (
              <tr key={r.order_id} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="py-1 pr-4">{new Date(r.created_at).toLocaleString()}</td>
                <td className="py-1 pr-4" style={{ color: r.auto ? "var(--gold)" : "var(--ink-2)" }}>
                  {r.auto ? "AUTO" : "manual"}
                </td>
                <td className="py-1 pr-4">{r.instrument}</td>
                <td className="py-1 pr-4">{r.direction}</td>
                <td className="py-1 pr-4">{Math.abs(r.units).toLocaleString()}</td>
                <td className="py-1 pr-4">{r.fill_price ?? "—"}</td>
                <td className="py-1 pr-4">{r.position_status ?? r.status}</td>
                <td className="py-1 pr-4"><Pnl v={r.realized_pnl} /></td>
                <td className="py-1 pr-4">
                  {r.signal_id && (
                    <a href={`/validation/${r.signal_id}`} className="underline" style={{ color: "var(--steel)" }}>signal</a>
                  )}{" "}
                  {r.analysis_id && (
                    <a href={`/command-center/${r.analysis_id}`} className="underline" style={{ color: "var(--steel)" }}>debate</a>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {audit.length === 0 && (
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>No paper orders yet.</p>
        )}
      </div>

      <Disclaimer backtest leverage />
    </div>
  );
}
