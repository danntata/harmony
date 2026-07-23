"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import ConvictionDial from "../../../components/ConvictionDial";
import Disclaimer from "../../../components/Disclaimer";
import { authFetch, getToken } from "../../../lib/auth";

/** SIH-C Mission Control: the strategy-first workflow, end to end. The cheap
 *  scan (Tier 1) hands its top matches to the expensive multi-agent debate
 *  (Tier 2), and the whole pipeline streams as one coherent story. */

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
};

const STAGES = ["Understanding strategy", "Scanning markets", "Top matches",
                "Running debate", "Recommendation"] as const;

function stageState(scan: Scan): Record<string, "done" | "active" | "pending"> {
  const esc = scan.escalations ?? [];
  const debated = esc.length > 0;
  const allDone = debated && esc.every((e) => e.status === "completed" || e.status === "failed");
  return {
    "Understanding strategy": "done",
    "Scanning markets": scan.status === "completed" ? "done"
      : scan.status === "running" ? "active" : "pending",
    "Top matches": scan.status === "completed" ? "done" : "pending",
    "Running debate": allDone ? "done" : debated ? "active"
      : scan.status === "completed" ? "pending" : "pending",
    "Recommendation": allDone ? "done" : "pending",
  };
}

export default function MissionControlPage() {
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

  // keep polling while anything is in flight
  useEffect(() => {
    if (!scan) return;
    const inFlight = scan.status === "running" || scan.status === "queued"
      || (scan.escalations ?? []).some((e) => e.status === "queued" || e.status === "running");
    if (!inFlight) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [scan, load]);

  async function escalate() {
    setEscalating(true);
    await authFetch(`/v1/scans/${scanId}/escalate`, { method: "POST" });
    setEscalating(false);
    load();
  }

  if (notFound) return <div className="glass p-8">Scan not found.</div>;
  if (!scan) return <div className="glass p-8 text-sm" style={{ color: "var(--ink-3)" }}>Loading…</div>;

  const states = stageState(scan);
  const matches = scan.results ?? [];
  const esc = scan.escalations ?? [];
  const escByTicker = Object.fromEntries(esc.map((e) => [e.ticker, e]));
  const topRec = esc.filter((e) => e.rating != null)
    .sort((a, b) => (b.conviction_score ?? 0) - (a.conviction_score ?? 0))[0];

  return (
    <div className="flex flex-col gap-4">
      <div className="glass px-5 py-3">
        <h1 className="font-display text-2xl">Mission Control</h1>
        <p className="text-xs" style={{ color: "var(--ink-3)" }}>
          Strategy: <b>{scan.spec_title}</b> — the cheap scan finds where your
          edge fits; the top {scan.top_k} escalate to the full multi-agent debate.
        </p>
      </div>

      {/* stage strip */}
      <div className="glass flex flex-wrap items-center gap-2 p-4">
        {STAGES.map((s, i) => {
          const st = states[s];
          return (
            <span key={s} className="flex items-center gap-2">
              <span className="flex items-center gap-1.5 rounded-full px-3 py-1 text-xs"
                style={st === "done"
                  ? { background: "color-mix(in srgb, var(--gain) 14%, transparent)", color: "var(--gain)" }
                  : st === "active"
                    ? { background: "color-mix(in srgb, var(--steel) 18%, transparent)", color: "var(--ink-1)" }
                    : { background: "color-mix(in srgb, var(--ink-3) 10%, transparent)", color: "var(--ink-3)" }}>
                {st === "done" ? "✓" : st === "active" ? "⟳" : "○"} {s}
                {s === "Scanning markets" && st === "active" && ` ${scan.progress_done}/${scan.progress_total}`}
              </span>
              {i < STAGES.length - 1 && <span style={{ color: "var(--ink-3)" }}>→</span>}
            </span>
          );
        })}
      </div>

      {/* recommendation banner (once debates land) */}
      {topRec && (
        <div className="glass flex flex-wrap items-center gap-4 p-5"
             style={{ border: "1px solid color-mix(in srgb, var(--gold) 40%, var(--border))" }}>
          <div className="flex flex-col">
            <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>Top recommendation</span>
            <span className="flex items-center gap-2">
              <a href={`/research/${topRec.ticker}`} className="font-mono text-xl font-bold hover:underline">{topRec.ticker}</a>
              {topRec.direction && (
                <span className="font-mono text-xs font-bold" style={{ color: topRec.direction === "buy" ? "var(--gain)" : "var(--loss)" }}>
                  {topRec.direction.toUpperCase()}
                </span>
              )}
              <span style={{ color: "var(--gold)" }}>{"★".repeat(topRec.rating ?? 0)}</span>
            </span>
          </div>
          <div className="ml-auto flex items-center gap-4">
            <ConvictionDial score={topRec.conviction_score} size={56} />
            {topRec.signal_id && (
              <a href={`/validation/${topRec.signal_id}`} className="text-xs underline" style={{ color: "var(--steel)" }}>
                Quant verdict →
              </a>
            )}
          </div>
        </div>
      )}

      {/* leaderboard */}
      {matches.length > 0 && (
        <section className="glass flex flex-col gap-2 p-5">
          <div className="flex items-center gap-3">
            <h2 className="text-sm font-semibold">Ranked matches</h2>
            <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>{matches.length} markets</span>
            {scan.status === "completed" && esc.length === 0 && (
              <button type="button" onClick={escalate} disabled={escalating}
                className="ml-auto rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50"
                style={{ background: "var(--gold)", color: "var(--ground)" }}>
                {escalating ? "Escalating…" : `Run the debate on top ${scan.top_k} →`}
              </button>
            )}
          </div>
          {matches.slice(0, 12).map((m, i) => {
            const e = escByTicker[m.ticker];
            const isTop = i < scan.top_k;
            return (
              <div key={m.ticker} className="flex items-center gap-3 rounded-xl p-2.5"
                   style={{ background: isTop ? "color-mix(in srgb, var(--gold) 8%, transparent)" : "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
                <span className="w-5 text-center font-mono text-xs" style={{ color: "var(--ink-3)" }}>{i + 1}</span>
                <a href={`/research/${m.ticker}`} className="w-20 font-mono text-sm font-bold hover:underline">{m.ticker}</a>
                <div className="h-2 w-24 overflow-hidden rounded-full" style={{ background: "var(--border)" }}>
                  <div className="h-full rounded-full" style={{ width: `${Math.min(100, m.score)}%`,
                    background: m.score >= 65 ? "var(--gain)" : m.score >= 40 ? "var(--gold)" : "var(--loss)" }} />
                </div>
                <span className="w-8 text-right font-mono text-xs">{Math.round(m.score)}</span>
                <span className="hidden flex-1 truncate text-[10px] lg:block" style={{ color: "var(--ink-3)" }}
                      title={m.reasons.join(" · ")}>{m.reasons[0] ?? "—"}</span>
                {/* debate rollup for the escalated ones */}
                {e ? (
                  <span className="ml-auto flex items-center gap-2 font-mono text-xs">
                    {e.status !== "completed" ? (
                      <span className="animate-pulse" style={{ color: "var(--steel)" }}>
                        {e.status === "failed" ? "debate failed" : "debating…"}
                      </span>
                    ) : (
                      <>
                        {e.rating != null && <span style={{ color: "var(--gold)" }}>{"★".repeat(e.rating)}</span>}
                        {e.conviction_score != null && <ConvictionDial score={e.conviction_score} size={34} />}
                        {e.signal_id && (
                          <a href={`/validation/${e.signal_id}`} className="underline" style={{ color: "var(--steel)" }}>verdict</a>
                        )}
                        {/* PS-E: one workflow — jump to this signal's Journey */}
                        {e.signal_id && (
                          <a href={`/journey?symbol=${m.ticker}`} className="underline" style={{ color: "var(--steel)" }}>journey</a>
                        )}
                      </>
                    )}
                  </span>
                ) : isTop && scan.status === "completed" ? (
                  <span className="ml-auto rounded-full px-2 py-0.5 text-[9px] font-bold tracking-wider"
                        style={{ color: "var(--gold)", background: "color-mix(in srgb, var(--gold) 16%, transparent)" }}>
                    TOP {scan.top_k}
                  </span>
                ) : null}
              </div>
            );
          })}
        </section>
      )}
      <Disclaimer />
    </div>
  );
}
