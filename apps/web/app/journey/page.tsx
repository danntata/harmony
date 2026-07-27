"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import FilterBar from "../../components/harmony/FilterBar";
import { authFetch, getToken } from "../../lib/auth";
import { price, relTime } from "../../lib/format";

/* Signal Journey — one place to watch the work move
   Generation → Validation → Gate → Operator → Execution → Outcome.

   Absorbs the former /ideas surface as a list view: a board and a list are two
   readings of the same rows, not two features. Cards advance on a short poll.

   The held-at-gate state does NOT use a coloured left border (the craft floor
   refuses coloured borders above 1px, and hue alone is never a state signal):
   it is an accented card carrying an explicit "Held" label. */

type Stage = {
  key: string; label: string; status: string; at: string | null;
  summary: Record<string, unknown> | null;
  artifact: { kind: string; id: string | null; path: string };
};

type Item = {
  signal: {
    id: string; ticker: string; asset_class: string; timeframe: string;
    direction: string; rating: number; status: string;
    operator_status: string | null; scan_id: string | null; created_at: string;
  };
  current_stage: string;
  stages: Stage[];
};

type Board = { stages: { key: string; label: string }[]; items: Item[] };

const STATUS_TONE: Record<string, string> = {
  done: "gain", running: "accent", pending: "neutral", held: "warn",
  rejected: "loss", failed: "loss", unavailable: "loss", skipped: "neutral",
};

function dwell(created: string): string {
  const ms = Date.now() - new Date(created).getTime();
  const h = Math.floor(ms / 3.6e6);
  if (h < 1) return `${Math.max(1, Math.floor(ms / 6e4))}m`;
  if (h < 24) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
}

function summaryLine(it: Item): string {
  const st = it.stages.find((s) => s.key === it.current_stage);
  const sum = st?.summary as Record<string, number | string | boolean | null> | null;
  if (!sum) return st?.label ?? "";
  if (it.current_stage === "validation" && sum.win_rate != null)
    return `win-rate ${Math.round(Number(sum.win_rate) * 100)}%`;
  if (it.current_stage === "gate" && sum.conviction_score != null)
    return `conviction ${Number(sum.conviction_score).toFixed(2)}${sum.contested ? " · contested" : ""}`;
  if (it.current_stage === "operator")
    return sum.operator_status ? `operator: ${sum.operator_status}` : "awaiting operator";
  if (it.current_stage === "execution" && sum.status)
    return `order ${sum.status}${sum.fill_price ? ` @ ${price(Number(sum.fill_price))}` : ""}`;
  if (it.current_stage === "outcome" && sum.outcome)
    return `${sum.outcome}${sum.realized_move_pct != null ? ` ${sum.realized_move_pct}%` : ""}`;
  if (it.current_stage === "generation" && sum.action)
    return `${sum.action} · ${sum.rating}★`;
  return st?.label ?? "";
}

function isHeld(it: Item): boolean {
  const gate = it.stages.find((s) => s.key === "gate");
  return it.current_stage === "gate" && Boolean(gate?.summary?.contested);
}

function Card({ it, onOpen }: { it: Item; onOpen: (it: Item) => void }) {
  const held = isHeld(it);
  return (
    <button
      type="button"
      onClick={() => onOpen(it)}
      className={`card card--interactive ${held ? "card--accent" : ""}`}
      style={{ padding: "var(--sp-3)", textAlign: "left", width: "100%" }}
    >
      <div className="row gap-2 row--baseline">
        <span className="mono w-600">{it.signal.ticker}</span>
        <span className="t-2xs dim">{it.signal.timeframe}</span>
        <span
          className={`t-2xs w-600 ${
            it.signal.direction === "buy" ? "gain" : it.signal.direction === "sell" ? "loss" : "dim"
          }`}
        >
          {it.signal.direction.toUpperCase()}
        </span>
        {it.signal.scan_id ? (
          <span className="t-2xs" style={{ color: "var(--accent-text)" }} title="from a strategy scan">
            scan
          </span>
        ) : null}
        <span className="t-2xs dim" style={{ marginLeft: "auto" }}>{dwell(it.signal.created_at)}</span>
      </div>

      <p className="t-xs mt-2" style={{ color: "var(--text-2)" }}>{summaryLine(it)}</p>

      {held ? (
        <span className="pill pill--warn mt-2">Held · needs you</span>
      ) : null}

      <div className="row gap-1 mt-2 row--wrap">
        {it.stages.map((s) => (
          <span
            key={s.key}
            title={`${s.label}: ${s.status}`}
            aria-label={`${s.label}: ${s.status}`}
            style={{
              width: 14, height: 3, borderRadius: "var(--r-full)",
              background: s.status === "pending" || s.status === "skipped"
                ? "var(--border-strong)"
                : `var(--${STATUS_TONE[s.status] === "accent" ? "accent" : STATUS_TONE[s.status] ?? "info"})`,
            }}
          />
        ))}
      </div>
    </button>
  );
}

export default function JourneyBoard() {
  const router = useRouter();
  const [board, setBoard] = useState<Board | null>(null);
  const [view, setView] = useState<"board" | "list">("board");
  const [drawer, setDrawer] = useState<{ path: string; title: string } | null>(null);
  const filterQS = useRef<string>("");

  const load = useCallback(() => {
    const qs = filterQS.current ? `?${filterQS.current}` : "";
    authFetch(`/v1/journey${qs}`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setBoard)
      .catch(() => {});
  }, []);

  const onFilter = useCallback((qs: string) => { filterQS.current = qs; load(); }, [load]);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
    const t = setInterval(load, 5_000);
    return () => clearInterval(t);
  }, [load, router]);

  function openDrill(it: Item) {
    const st = it.stages.find((s) => s.key === it.current_stage) ?? it.stages[0];
    setDrawer({ path: st.artifact.path, title: `${it.signal.ticker} · ${st.label}` });
  }

  if (!board) {
    return <p className="dim">Loading the pipeline…</p>;
  }

  const byStage: Record<string, Item[]> = {};
  for (const st of board.stages) byStage[st.key] = [];
  for (const it of board.items) (byStage[it.current_stage] ??= []).push(it);
  const heldCount = board.items.filter(isHeld).length;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Pipeline</p>
          <h1 className="page-head__title mt-1">Signal Journey</h1>
          <p className="page-head__sub">
            Every idea, from the agents’ verdict through the quant desk and your
            decision to the outcome.
          </p>
        </div>
        <div className="page-head__actions">
          {heldCount > 0 ? (
            <span className="pill pill--warn">{heldCount} held</span>
          ) : null}
          <div className="segmented" role="group" aria-label="View">
            {(["board", "list"] as const).map((v) => (
              <button
                key={v}
                type="button"
                className="segmented__btn"
                aria-pressed={view === v}
                onClick={() => setView(v)}
              >
                {v}
              </button>
            ))}
          </div>
        </div>
      </div>

      <FilterBar onChange={onFilter} />

      {board.items.length === 0 ? (
        <section className="card">
          <div className="empty">
            <p className="empty__title">Nothing in the pipeline</p>
            <p className="empty__body">
              Ideas appear once an analysis reaches conviction. Adjust the
              filters above, or start a run from the Command Center.
            </p>
            <a className="btn btn--primary btn--sm mt-4" href="/command-center">
              Run an analysis
            </a>
          </div>
        </section>
      ) : view === "board" ? (
        <div className="grid g-auto-sm gap-3" style={{ alignItems: "start" }}>
          {board.stages.map((col) => (
            <section key={col.key} className="col gap-2" aria-labelledby={`col-${col.key}`}>
              <div className="row row--between" style={{ padding: "0 var(--sp-1)" }}>
                <span className="label" id={`col-${col.key}`}>{col.label}</span>
                <span className="t-2xs dim">{byStage[col.key]?.length ?? 0}</span>
              </div>
              <div className="col gap-2 list-scroll--tall list-scroll">
                {(byStage[col.key] ?? []).map((it) => (
                  <Card key={it.signal.id} it={it} onOpen={openDrill} />
                ))}
              </div>
            </section>
          ))}
        </div>
      ) : (
        <section className="card card--flush">
          <div className="table-wrap table-wrap--scroll">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Instrument</th>
                  <th scope="col">Stage</th>
                  <th scope="col">Where it stands</th>
                  <th scope="col">Operator</th>
                  <th scope="col" className="tr">Age</th>
                </tr>
              </thead>
              <tbody>
                {board.items.map((it) => (
                  <tr key={it.signal.id}>
                    <td>
                      <a
                        href={`/validation/${it.signal.id}`}
                        className="table__sym"
                      >{it.signal.ticker}</a>{" "}
                      <span className="table__sub">
                        {it.signal.timeframe} · {it.signal.direction}
                      </span>
                    </td>
                    <td>
                      <span className={`pill pill--${isHeld(it) ? "warn" : "neutral"}`}>
                        {it.stages.find((s) => s.key === it.current_stage)?.label ?? it.current_stage}
                      </span>
                    </td>
                    <td className="t-xs dim truncate" style={{ maxWidth: "16rem" }}>
                      {summaryLine(it)}
                    </td>
                    <td>
                      {it.signal.operator_status ? (
                        <span className="pill pill--outline">{it.signal.operator_status}</span>
                      ) : (
                        <span className="t-2xs dim">—</span>
                      )}
                    </td>
                    <td className="num tr">{relTime(it.signal.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Drill-down reuses the real surface rather than a second detail view. */}
      {drawer ? (
        <div
          className="sheet-backdrop"
          onClick={() => setDrawer(null)}
          style={{ justifyContent: "flex-end", alignItems: "stretch" }}
        >
          <div
            className="sheet"
            role="dialog"
            aria-modal="true"
            aria-label={drawer.title}
            onClick={(e) => e.stopPropagation()}
            style={{
              width: "min(56rem, 100%)", height: "100%", maxHeight: "100%",
              display: "flex", flexDirection: "column", borderRadius: 0,
            }}
          >
            <div className="sheet__head">
              <h2 className="sheet__title">{drawer.title}</h2>
              <a className="btn btn--ghost btn--sm" href={drawer.path}>Open full page</a>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                onClick={() => setDrawer(null)}
              >
                Close
              </button>
            </div>
            <iframe
              src={drawer.path}
              title={drawer.title}
              style={{ flex: 1, border: 0, width: "100%" }}
            />
          </div>
        </div>
      ) : null}
    </>
  );
}
