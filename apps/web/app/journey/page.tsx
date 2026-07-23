"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import FilterBar from "../../components/FilterBar";
import { authFetch, getToken } from "../../lib/auth";

// PS-E: the Signal Journey board — one place to watch the work move
// Generation → Validation → Gate → Operator → Execution → Outcome. Cards live
// in their current stage and advance on a short poll (no manual refresh).
// Drill-downs reuse existing surfaces in a drawer (zero new detail components).

type Stage = { key: string; label: string; status: string; at: string | null; summary: any; artifact: { kind: string; id: string | null; path: string } };
type Item = {
  signal: { id: string; ticker: string; asset_class: string; timeframe: string; direction: string; rating: number; status: string; operator_status: string | null; scan_id: string | null; created_at: string };
  current_stage: string;
  stages: Stage[];
};
type Board = { stages: { key: string; label: string }[]; items: Item[] };

const STATUS_COLOR: Record<string, string> = {
  done: "var(--gain)", running: "var(--steel)", pending: "var(--ink-3)",
  held: "var(--gold)", rejected: "var(--loss)", failed: "var(--loss)",
  unavailable: "var(--loss)", skipped: "var(--ink-3)",
};

function dwell(created: string): string {
  const ms = Date.now() - new Date(created).getTime();
  const h = Math.floor(ms / 3.6e6);
  if (h < 1) return `${Math.max(1, Math.floor(ms / 6e4))}m`;
  if (h < 24) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
}

function StageChip({ s }: { s: Stage }) {
  return (
    <span className="rounded px-1 text-[9px] font-bold uppercase" title={`${s.label}: ${s.status}`}
      style={{ color: STATUS_COLOR[s.status] ?? "var(--ink-3)" }}>
      {s.label[0]}
    </span>
  );
}

function summaryLine(it: Item): string {
  const st = it.stages.find((s) => s.key === it.current_stage);
  const sum = st?.summary;
  if (!sum) return st?.label ?? "";
  if (it.current_stage === "validation" && sum.win_rate != null) return `win-rate ${Math.round(sum.win_rate * 100)}%`;
  if (it.current_stage === "gate" && sum.conviction_score != null) return `conviction ${sum.conviction_score.toFixed(2)}${sum.contested ? " · contested" : ""}`;
  if (it.current_stage === "operator") return sum.operator_status ? `operator: ${sum.operator_status}` : "awaiting operator";
  if (it.current_stage === "execution" && sum.status) return `order ${sum.status}${sum.fill_price ? ` @ ${sum.fill_price}` : ""}`;
  if (it.current_stage === "outcome" && sum.outcome) return `${sum.outcome}${sum.realized_move_pct != null ? ` ${sum.realized_move_pct}%` : ""}`;
  if (it.current_stage === "generation" && sum.action) return `${sum.action} · ${sum.rating}★`;
  return st?.label ?? "";
}

export default function JourneyBoard() {
  const router = useRouter();
  const [board, setBoard] = useState<Board | null>(null);
  const [drawer, setDrawer] = useState<{ path: string; title: string } | null>(null);
  const filterQS = useRef<string>("");

  const load = useCallback(() => {
    const qs = filterQS.current ? `?${filterQS.current}` : "";
    authFetch(`/v1/journey${qs}`)
      .then((r) => r.json())
      .then(setBoard)
      .catch(() => {});
  }, []);

  const onFilter = useCallback((qs: string) => { filterQS.current = qs; load(); }, [load]);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
    const t = setInterval(load, 4000); // live advance, no manual refresh
    return () => clearInterval(t);
  }, [load, router]);

  function openDrill(it: Item) {
    const st = it.stages.find((s) => s.key === it.current_stage) ?? it.stages[0];
    setDrawer({ path: st.artifact.path, title: `${it.signal.ticker} · ${st.label}` });
  }

  function copyMcp(id: string) {
    navigator.clipboard?.writeText(`explain_signal("${id}")`).catch(() => {});
  }

  if (!board) return <p style={{ color: "var(--ink-3)" }}>Loading the pipeline…</p>;

  const byStage: Record<string, Item[]> = {};
  for (const st of board.stages) byStage[st.key] = [];
  for (const it of board.items) (byStage[it.current_stage] ??= []).push(it);

  return (
    <div className="flex flex-col gap-4">
      <div className="glass flex items-center gap-3 px-5 py-3">
        <h1 className="font-display text-2xl">Signal Journey</h1>
        <span className="text-sm" style={{ color: "var(--ink-3)" }}>
          watch each idea move Generation → Validation → Gate → Operator → Execution → Outcome
        </span>
      </div>

      <FilterBar onChange={onFilter} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        {board.stages.map((col) => (
          <div key={col.key} className="flex flex-col gap-2">
            <div className="flex items-center justify-between px-1">
              <span className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
                {col.label}
              </span>
              <span className="text-[10px]" style={{ color: "var(--ink-3)" }}>{byStage[col.key]?.length ?? 0}</span>
            </div>
            <div className="flex flex-col gap-2">
              {(byStage[col.key] ?? []).map((it) => {
                const held = it.current_stage === "gate" && it.stages.find((s) => s.key === "gate")?.summary?.contested;
                return (
                  <button key={it.signal.id} type="button" onClick={() => openDrill(it)}
                    className="glass flex flex-col gap-1 rounded-xl p-2.5 text-left"
                    style={held ? { borderLeft: "3px solid var(--gold)" } : undefined}>
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-sm font-bold">{it.signal.ticker}</span>
                      <span className="text-[10px]" style={{ color: "var(--ink-3)" }}>{it.signal.timeframe}</span>
                      <span className="text-[10px] font-semibold uppercase"
                        style={{ color: it.signal.direction === "buy" ? "var(--gain)" : it.signal.direction === "sell" ? "var(--loss)" : "var(--ink-3)" }}>
                        {it.signal.direction}
                      </span>
                      {it.signal.scan_id && <span title="from a strategy scan" style={{ color: "var(--gold)" }}>⚑</span>}
                      <span className="ml-auto text-[10px]" style={{ color: "var(--ink-3)" }}>{dwell(it.signal.created_at)}</span>
                    </div>
                    <div className="text-[11px]" style={{ color: "var(--ink-2)" }}>{summaryLine(it)}</div>
                    <div className="flex gap-0.5">{it.stages.map((s) => <StageChip key={s.key} s={s} />)}</div>
                    {/* PS-E operator handoff: gate/operator cards route to the
                        Fincept deck; the operator's approve/reject lands back
                        here on the next poll (FIN-B judgment axis). */}
                    {(it.current_stage === "gate" || it.current_stage === "operator") && (
                      <div className="mt-1 flex items-center gap-2 border-t pt-1" style={{ borderColor: "var(--border)" }}
                           onClick={(e) => e.stopPropagation()}>
                        <a href="/terminal" className="text-[10px] underline" style={{ color: "var(--gold)" }}>
                          Open in Terminal ↗
                        </a>
                        <button type="button" onClick={() => copyMcp(it.signal.id)}
                          className="text-[10px] underline" style={{ color: "var(--steel)" }}
                          title={`Copy explain_signal("${it.signal.id}") for the Fincept command deck`}>
                          copy explain_signal()
                        </button>
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {drawer && (
        <div className="fixed inset-0 z-[90] flex justify-end" style={{ background: "color-mix(in srgb, black 40%, transparent)" }}
             onClick={() => setDrawer(null)}>
          <div className="flex h-full w-full max-w-3xl flex-col" style={{ background: "var(--ground)" }}
               onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center gap-3 border-b px-4 py-2" style={{ borderColor: "var(--border)" }}>
              <span className="font-display">{drawer.title}</span>
              <a href={drawer.path} className="text-xs underline" style={{ color: "var(--steel)" }}>open full page ↗</a>
              <button type="button" onClick={() => setDrawer(null)} className="ml-auto text-sm" style={{ color: "var(--ink-2)" }}>✕ close</button>
            </div>
            {/* reuse the existing surface — zero new detail components */}
            <iframe src={drawer.path} title={drawer.title} className="flex-1 border-0" />
          </div>
        </div>
      )}
    </div>
  );
}
