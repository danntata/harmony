"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Disclaimer from "../../components/Disclaimer";
import SessionClock from "../../components/SessionClock";
import { authFetch, getToken } from "../../lib/auth";
import { useFlags } from "../../lib/flags";

type Snapshot = { ticker: string; sector?: string; price: number | null; day_pct?: number; week_pct?: number };
type Markets = {
  indices: Snapshot[];
  sectors: Snapshot[];
  fear_greed: { score: number; label: string; components: Record<string, number>; methodology: string };
  earnings: { available: boolean; watchlist: { ticker: string; name: string; report_date: string }[]; upcoming: { ticker: string; name: string; report_date: string }[] };
  trending: { ticker: string; runs: number; watched: boolean }[];
};

function pctColor(v: number | undefined): string {
  if (v == null) return "var(--ink-3)";
  return v >= 0 ? "var(--gain)" : "var(--loss)";
}

function heat(v: number | undefined): string {
  if (v == null) return "transparent";
  const capped = Math.max(-4, Math.min(4, v));
  const color = capped >= 0 ? "var(--gain)" : "var(--loss)";
  return `color-mix(in srgb, ${color} ${Math.abs(capped) * 12}%, transparent)`;
}

export default function MarketsPage() {
  const router = useRouter();
  const flags = useFlags();
  const [data, setData] = useState<Markets | null>(null);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    if (flags && !flags.markets) return; // retired — don't fetch
    authFetch("/v1/markets").then((r) => r.json()).then(setData).catch(() => {});
  }, [router, flags]);

  // PS-B: retired behind a flag — market overview lives in the Terminal tab
  // (Fincept's free data/charts/news). Code stays; this is the pointer.
  if (flags && !flags.markets) {
    return (
      <div className="glass flex flex-col items-center gap-3 p-10 text-center">
        <p className="font-display text-xl">Market overview moved to the Terminal</p>
        <p className="max-w-md text-sm" style={{ color: "var(--ink-2)" }}>
          Sector heatmaps, breadth, the economic calendar, and news now live in
          the operator <b>Terminal</b> (Fincept), which does them richer and for
          free. Harmony stays focused on the analysis → validation → execution
          pipeline.
        </p>
        <a href="/terminal" className="rounded-xl px-4 py-1.5 text-sm font-semibold"
           style={{ background: "var(--steel)", color: "var(--ground)" }}>
          Open the Terminal →
        </a>
      </div>
    );
  }

  if (!data) return <p style={{ color: "var(--ink-3)" }}>Loading markets…</p>;

  const fg = data.fear_greed;

  return (
    <div className="flex flex-col gap-5">
      <SessionClock />
      {/* indices strip */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {data.indices.map((i) => (
          <div key={i.ticker} className="glass p-4">
            <div className="font-mono text-sm font-bold">{i.ticker}</div>
            <div className="font-mono text-lg">{i.price ?? "—"}</div>
            <div className="font-mono text-xs" style={{ color: pctColor(i.day_pct) }}>
              {i.day_pct != null ? `${i.day_pct > 0 ? "+" : ""}${i.day_pct}% today` : ""}
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {/* fear & greed */}
        <div className="glass p-5">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Market mood
          </h2>
          <div className="flex items-center gap-4">
            <div className="font-mono text-4xl font-bold" style={{ color: fg.score >= 60 ? "var(--gain)" : fg.score < 40 ? "var(--loss)" : "var(--gold)" }}>
              {fg.score}
            </div>
            <div>
              <div className="font-display text-lg capitalize">{fg.label}</div>
              <div className="text-[10px]" style={{ color: "var(--ink-3)" }}>
                breadth {fg.components.breadth} · momentum {fg.components.momentum} · calm {fg.components.calm}
              </div>
            </div>
          </div>
          <div className="mt-3 h-2 w-full rounded-full" style={{ background: "linear-gradient(90deg, var(--loss), var(--gold), var(--gain))" }}>
            <div className="relative -top-0.5 h-3 w-1 rounded" style={{ marginLeft: `${fg.score}%`, background: "var(--ink)" }} />
          </div>
          <p className="mt-3 text-[10px] leading-relaxed" style={{ color: "var(--ink-3)" }}>
            {fg.methodology}
          </p>
        </div>

        {/* sector heatmap */}
        <div className="glass p-5 lg:col-span-2">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Sector rotation — 5 day
          </h2>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4">
            {data.sectors.map((s) => (
              <div key={s.ticker} className="rounded-lg border p-2.5" style={{ borderColor: "var(--border)", background: heat(s.week_pct) }}>
                <div className="text-xs font-semibold">{s.sector}</div>
                <div className="font-mono text-[10px]" style={{ color: "var(--ink-3)" }}>{s.ticker}</div>
                <div className="font-mono text-sm" style={{ color: pctColor(s.week_pct) }}>
                  {s.week_pct != null ? `${s.week_pct > 0 ? "+" : ""}${s.week_pct}%` : "—"}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* earnings calendar */}
        <div className="glass p-5">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Earnings calendar
          </h2>
          {!data.earnings.available ? (
            <p className="text-sm" style={{ color: "var(--ink-3)" }}>
              Calendar unavailable — the market-data provider is rate-limited or
              the key is missing. It refreshes daily.
            </p>
          ) : (
            <ul className="flex flex-col text-sm">
              {[...data.earnings.watchlist,
                ...data.earnings.upcoming.filter(
                  (u) => !data.earnings.watchlist.some((w) => w.ticker === u.ticker),
                )].slice(0, 12).map((e) => (
                <li key={`${e.ticker}-${e.report_date}`} className="flex items-center gap-3 border-t py-1.5 first:border-0" style={{ borderColor: "var(--border)" }}>
                  <a href={`/research/${e.ticker}`} className="font-mono font-bold hover:underline">{e.ticker}</a>
                  <span className="truncate text-xs" style={{ color: "var(--ink-3)" }}>{e.name}</span>
                  <span className="ml-auto font-mono text-xs">{e.report_date}</span>
                  {data.earnings.watchlist.some((w) => w.ticker === e.ticker) && (
                    <span style={{ color: "var(--gold)" }} title="on your watchlist">★</span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* trending */}
        <div className="glass p-5">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Trending in your workspace — 7 days
          </h2>
          {data.trending.length === 0 ? (
            <p className="text-sm" style={{ color: "var(--ink-3)" }}>No analyses this week yet.</p>
          ) : (
            <ul className="flex flex-col text-sm">
              {data.trending.map((t) => (
                <li key={t.ticker} className="flex items-center gap-3 border-t py-1.5 first:border-0" style={{ borderColor: "var(--border)" }}>
                  <a href={`/research/${t.ticker}`} className="font-mono font-bold hover:underline">{t.ticker}</a>
                  {t.watched && <span style={{ color: "var(--gold)" }}>★</span>}
                  <span className="ml-auto font-mono text-xs" style={{ color: "var(--ink-2)" }}>
                    {t.runs} {t.runs === 1 ? "analysis" : "analyses"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <Disclaimer />
    </div>
  );
}
