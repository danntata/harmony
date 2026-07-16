"use client";

import { useCallback, useEffect, useState } from "react";
import { authFetch } from "../lib/auth";

/** VT-B Demo Portfolio: paper execution results, strictly separate from the
 *  tracked real holdings above it. Hidden until execution is enabled. */

type PaperPos = {
  id: string; instrument: string; direction: string; units: number;
  entry_price: number; stop_loss: number | null; take_profit: number | null;
  status: string; close_price: number | null; close_reason: string | null;
  realized_pnl: number | null; unrealized_pnl: number | null;
  opened_at: string; closed_at: string | null;
};

type Portfolio = {
  open: PaperPos[]; closed: PaperPos[];
  summary: { open_count: number; closed_count: number; win_rate: number | null;
             realized_pnl: number; expectancy: number | null };
  equity_curve: { t: string; pnl: number }[];
};

function Pnl({ v }: { v: number | null }) {
  if (v == null) return <span style={{ color: "var(--ink-3)" }}>—</span>;
  return (
    <span style={{ color: v >= 0 ? "var(--gain)" : "var(--loss)" }}>
      {v >= 0 ? "+" : "−"}${Math.abs(v).toLocaleString(undefined, { maximumFractionDigits: 2 })}
    </span>
  );
}

export default function DemoPortfolio() {
  const [status, setStatus] = useState<{ enabled: boolean; halted: boolean } | null>(null);
  const [pf, setPf] = useState<Portfolio | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    authFetch("/v1/execution/status").then((r) => r.json()).then(setStatus).catch(() => {});
    authFetch("/v1/execution/portfolio").then((r) => r.json()).then(setPf).catch(() => {});
  }, []);
  useEffect(load, [load]);

  async function toggleHalt() {
    if (!status) return;
    setBusy(true);
    await authFetch(`/v1/execution/${status.halted ? "resume" : "halt"}`, { method: "POST" });
    setBusy(false);
    load();
  }

  if (!status?.enabled || !pf) return null;
  const s = pf.summary;

  return (
    <section className="glass flex flex-col gap-3 p-5">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-display text-lg font-semibold">Demo Portfolio</h2>
        <span className="rounded-full px-2 py-0.5 text-[10px] font-bold tracking-wider"
              style={{ color: "var(--steel)", background: "color-mix(in srgb, var(--steel) 14%, transparent)" }}>
          PAPER — NOT REAL MONEY
        </span>
        <button
          type="button" onClick={toggleHalt} disabled={busy}
          className="ml-auto rounded-xl px-3 py-1 text-xs font-semibold disabled:opacity-50"
          style={status.halted
            ? { background: "var(--gain)", color: "var(--ground)" }
            : { background: "color-mix(in srgb, var(--loss) 18%, transparent)", color: "var(--loss)" }}
        >
          {status.halted ? "Resume demo trading" : "⛔ Halt all demo trading"}
        </button>
      </div>

      <div className="flex flex-wrap gap-6 font-mono text-sm">
        <span>open <b>{s.open_count}</b></span>
        <span>closed <b>{s.closed_count}</b></span>
        <span>win rate <b>{s.win_rate != null ? `${(s.win_rate * 100).toFixed(0)}%` : "—"}</b></span>
        <span>realized <Pnl v={s.realized_pnl} /></span>
        <span>expectancy <Pnl v={s.expectancy} /></span>
      </div>

      {pf.equity_curve.length > 1 && (
        <svg viewBox="0 0 640 60" className="w-full" preserveAspectRatio="none" aria-hidden>
          {(() => {
            const vals = pf.equity_curve.map((p) => p.pnl);
            const min = Math.min(...vals, 0); const max = Math.max(...vals, 0);
            const span = max - min || 1;
            const pts = vals.map((v, i) =>
              `${(i / (vals.length - 1)) * 640},${54 - ((v - min) / span) * 48}`).join(" ");
            const zero = 54 - ((0 - min) / span) * 48;
            return (
              <>
                <line x1="0" x2="640" y1={zero} y2={zero} stroke="var(--border)" strokeDasharray="4 4" />
                <polyline points={pts} fill="none" stroke="var(--steel)" strokeWidth="1.5" />
              </>
            );
          })()}
        </svg>
      )}

      {[["Open positions", pf.open], ["Closed trades", pf.closed.slice(0, 20)]].map(
        ([title, rows]) =>
          (rows as PaperPos[]).length > 0 && (
            <div key={title as string} className="overflow-x-auto">
              <h3 className="mb-1 text-xs" style={{ color: "var(--ink-3)" }}>{title as string}</h3>
              <table className="w-full text-xs">
                <thead>
                  <tr style={{ color: "var(--ink-3)" }}>
                    {["instrument", "side", "units", "entry", "SL", "TP",
                      title === "Open positions" ? "unrealized" : "closed @",
                      title === "Open positions" ? "" : "P&L"].map((h) => (
                      <th key={h} className="pb-1 pr-4 text-left font-normal uppercase tracking-wider text-[9px]">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="font-mono">
                  {(rows as PaperPos[]).map((p) => (
                    <tr key={p.id} style={{ borderTop: "1px solid var(--border)" }}>
                      <td className="py-1 pr-4">{p.instrument}</td>
                      <td className="py-1 pr-4" style={{ color: p.units > 0 ? "var(--gain)" : "var(--loss)" }}>
                        {p.units > 0 ? "long" : "short"}
                      </td>
                      <td className="py-1 pr-4">{Math.abs(p.units).toLocaleString()}</td>
                      <td className="py-1 pr-4">{p.entry_price}</td>
                      <td className="py-1 pr-4">{p.stop_loss ?? "—"}</td>
                      <td className="py-1 pr-4">{p.take_profit ?? "—"}</td>
                      {p.status === "open" ? (
                        <>
                          <td className="py-1 pr-4"><Pnl v={p.unrealized_pnl} /></td>
                          <td />
                        </>
                      ) : (
                        <>
                          <td className="py-1 pr-4">{p.close_price} <span style={{ color: "var(--ink-3)" }}>({p.close_reason})</span></td>
                          <td className="py-1 pr-4"><Pnl v={p.realized_pnl} /></td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ),
      )}
      <p className="text-[10px]" style={{ color: "var(--ink-3)" }}>
        Simulated demo-account results — hypothetical, not indicative of future performance.
      </p>
    </section>
  );
}
