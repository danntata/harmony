"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Disclaimer from "../../components/Disclaimer";
import { authFetch, getToken } from "../../lib/auth";

type Performance = {
  closed_total: number;
  active_total: number;
  outcome_distribution: Record<string, number>;
  win_rate: number | null;
  avg_realized_move_pct: number | null;
  avg_alpha_vs_spy: number | null;
  by_rating: { rating: number; n: number; win_rate: number | null; avg_alpha: number | null }[];
  monthly_win_rate: { month: string; n: number; win_rate: number }[];
  recent_closed: {
    ticker: string; direction: string; rating: number; status: string;
    outcome: string | null; realized_move_pct: number | null;
    alpha_vs_spy: number | null; closed_at: string | null;
  }[];
  reflections_pending: boolean;
};

const OUTCOME_COLOR: Record<string, string> = {
  win: "var(--gain)", loss: "var(--loss)", neutral: "var(--ink-3)",
};

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="glass p-4">
      <div className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
        {label}
      </div>
      <div className="font-mono text-xl font-semibold">{value}</div>
      {sub && <div className="text-[10px]" style={{ color: "var(--ink-3)" }}>{sub}</div>}
    </div>
  );
}

export default function PerformancePage() {
  const router = useRouter();
  const [data, setData] = useState<Performance | null>(null);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    authFetch("/v1/performance").then((r) => r.json()).then(setData).catch(() => {});
  }, [router]);

  if (!data) return <p style={{ color: "var(--ink-3)" }}>Loading…</p>;

  const dist = data.outcome_distribution;
  const distTotal = Object.values(dist).reduce((a, b) => a + b, 0) || 1;

  return (
    <div className="flex flex-col gap-5">
      <div className="glass px-5 py-3">
        <h1 className="font-display text-2xl">Fund performance</h1>
        <p className="text-xs" style={{ color: "var(--ink-3)" }}>
          Outcomes of closed trade ideas vs the SPY benchmark over each idea's
          lifetime. Shorts are benchmarked against −SPY.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Tile label="Closed ideas" value={String(data.closed_total)} sub={`${data.active_total} active`} />
        <Tile label="Win rate" value={data.win_rate != null ? `${data.win_rate}%` : "—"} sub="win = > +1% realized" />
        <Tile label="Avg realized move" value={data.avg_realized_move_pct != null ? `${data.avg_realized_move_pct}%` : "—"} />
        <Tile label="Avg alpha vs SPY" value={data.avg_alpha_vs_spy != null ? `${data.avg_alpha_vs_spy}%` : "—"} />
      </div>

      {data.closed_total === 0 ? (
        <div className="glass p-8">
          <p className="font-display text-xl mb-2">No closed ideas yet</p>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>
            Accuracy statistics accumulate as trade ideas hit their targets,
            stops, or expiry.
          </p>
        </div>
      ) : (
        <>
          {/* outcome distribution bar */}
          <div className="glass p-5">
            <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
              Outcome distribution
            </h2>
            <div className="flex h-5 w-full overflow-hidden rounded-lg">
              {Object.entries(dist).map(([outcome, n]) => (
                <div key={outcome} title={`${outcome}: ${n}`}
                  style={{ width: `${(n / distTotal) * 100}%`, background: OUTCOME_COLOR[outcome] ?? "var(--border)" }} />
              ))}
            </div>
            <div className="mt-2 flex gap-4 text-xs" style={{ color: "var(--ink-2)" }}>
              {Object.entries(dist).map(([outcome, n]) => (
                <span key={outcome}>
                  <b style={{ color: OUTCOME_COLOR[outcome] }}>■</b> {outcome} {n}
                </span>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {/* effectiveness by rating tier */}
            <div className="glass p-5">
              <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
                Signal effectiveness by rating
              </h2>
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-[10px] uppercase" style={{ color: "var(--ink-3)" }}>
                    <th className="pb-1">Rating</th><th>N</th><th>Win rate</th><th>Avg alpha</th>
                  </tr>
                </thead>
                <tbody className="font-mono">
                  {data.by_rating.map((t) => (
                    <tr key={t.rating} className="border-t" style={{ borderColor: "var(--border)" }}>
                      <td className="py-1.5" style={{ color: "var(--gold)" }}>
                        {"★".repeat(t.rating)}
                      </td>
                      <td>{t.n}</td>
                      <td>{t.win_rate != null ? `${t.win_rate}%` : "—"}</td>
                      <td style={{ color: (t.avg_alpha ?? 0) >= 0 ? "var(--gain)" : "var(--loss)" }}>
                        {t.avg_alpha != null ? `${t.avg_alpha > 0 ? "+" : ""}${t.avg_alpha}%` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* monthly trend */}
            <div className="glass p-5">
              <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
                Win rate by month
              </h2>
              <div className="flex h-28 items-end gap-2">
                {data.monthly_win_rate.map((m) => (
                  <div key={m.month} className="flex flex-1 flex-col items-center gap-1">
                    <div className="w-full rounded-t" title={`${m.month}: ${m.win_rate}% (n=${m.n})`}
                      style={{ height: `${m.win_rate}%`, background: "var(--steel)", minHeight: 2 }} />
                    <span className="text-[9px] font-mono" style={{ color: "var(--ink-3)" }}>
                      {m.month.slice(5)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* recent closed table */}
          <div className="glass overflow-x-auto p-5">
            <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
              Recent closed ideas
            </h2>
            <table className="w-full text-sm" style={{ minWidth: "36rem" }}>
              <thead>
                <tr className="text-left text-[10px] uppercase" style={{ color: "var(--ink-3)" }}>
                  <th className="pb-1">Ticker</th><th>Dir</th><th>Rating</th>
                  <th>Close</th><th>Realized</th><th>Alpha</th><th>Closed</th>
                </tr>
              </thead>
              <tbody className="font-mono">
                {data.recent_closed.map((s, i) => (
                  <tr key={`${s.ticker}-${i}`} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <td className="py-1.5 font-bold">
                      <a href={`/research/${s.ticker}`} className="hover:underline">{s.ticker}</a>
                    </td>
                    <td className="uppercase">{s.direction}</td>
                    <td style={{ color: "var(--gold)" }}>{s.rating}★</td>
                    <td>{s.status}{s.outcome ? ` · ${s.outcome}` : ""}</td>
                    <td style={{ color: (s.realized_move_pct ?? 0) >= 0 ? "var(--gain)" : "var(--loss)" }}>
                      {s.realized_move_pct != null ? `${s.realized_move_pct > 0 ? "+" : ""}${s.realized_move_pct}%` : "—"}
                    </td>
                    <td style={{ color: (s.alpha_vs_spy ?? 0) >= 0 ? "var(--gain)" : "var(--loss)" }}>
                      {s.alpha_vs_spy != null ? `${s.alpha_vs_spy > 0 ? "+" : ""}${s.alpha_vs_spy}%` : "—"}
                    </td>
                    <td style={{ color: "var(--ink-3)" }}>
                      {s.closed_at ? new Date(s.closed_at).toLocaleDateString() : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {data.reflections_pending && (
        <p className="text-xs" style={{ color: "var(--ink-3)" }}>
          "What the fund learned" — the Portfolio Manager's reflection excerpts —
          appears once the real engine's decision log is being ingested.
        </p>
      )}
      <Disclaimer />
    </div>
  );
}
