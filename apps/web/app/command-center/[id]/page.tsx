"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { eventsUrl, getToken } from "../../../lib/auth";

// Mirrors docs/03-api-design.md §3.4
const EVENT_TYPES = [
  "analysis.started",
  "checkpoint.resumed",
  "agent.started",
  "agent.reasoning",
  "agent.completed",
  "debate.round",
  "debate.verdict",
  "trade.proposal",
  "risk.assessment",
  "decision.final",
  "analysis.completed",
  "analysis.failed",
  "analysis.canceled",
] as const;

type StreamEvent = { seq: number; event: string; data: Record<string, unknown> };

const PIPELINE: { agent: string; label: string; team: string }[] = [
  { agent: "fundamentals", label: "Fundamentals", team: "Analysts" },
  { agent: "sentiment", label: "Sentiment", team: "Analysts" },
  { agent: "news", label: "News", team: "Analysts" },
  { agent: "technical", label: "Technical", team: "Analysts" },
  { agent: "bull", label: "Bull", team: "Research" },
  { agent: "bear", label: "Bear", team: "Research" },
  { agent: "research_manager", label: "Research Mgr", team: "Research" },
  { agent: "trader", label: "Trader", team: "Trader" },
  { agent: "risk_aggressive", label: "Aggressive", team: "Risk" },
  { agent: "risk_neutral", label: "Neutral", team: "Risk" },
  { agent: "risk_conservative", label: "Conservative", team: "Risk" },
  { agent: "portfolio_manager", label: "Portfolio Mgr", team: "PM" },
];

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY",
  buy: "BUY",
  hold: "HOLD",
  sell: "SELL",
  strong_sell: "STRONG SELL",
};

export default function CommandCenter() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!id) return;
    if (!getToken()) {
      router.push("/login");
      return;
    }
    const es = new EventSource(eventsUrl(id));
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    for (const type of EVENT_TYPES) {
      es.addEventListener(type, (e) => {
        const msg = e as MessageEvent;
        const ev: StreamEvent = {
          seq: Number(msg.lastEventId),
          event: type,
          data: JSON.parse(msg.data),
        };
        setEvents((prev) =>
          prev.some((p) => p.seq === ev.seq) ? prev : [...prev, ev],
        );
        if (
          type === "analysis.completed" ||
          type === "analysis.failed" ||
          type === "analysis.canceled"
        ) {
          es.close();
        }
      });
    }
    return () => es.close();
  }, [id]);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [events]);

  const agentState = useMemo(() => {
    const state: Record<string, "pending" | "active" | "done"> = {};
    for (const p of PIPELINE) state[p.agent] = "pending";
    for (const ev of events) {
      const agent = ev.data.agent as string | undefined;
      if (ev.event === "agent.started" && agent) state[agent] = "active";
      if (ev.event === "agent.completed" && agent) state[agent] = "done";
    }
    return state;
  }, [events]);

  const decision = events.find((e) => e.event === "decision.final")?.data;
  const completed = events.find((e) => e.event === "analysis.completed")?.data;
  const failed = events.find((e) => e.event === "analysis.failed")?.data;
  const started = events.find((e) => e.event === "analysis.started")?.data;
  const running = events.length > 0 && !completed && !failed;

  const reasoning = events.filter(
    (e) =>
      e.event === "agent.reasoning" ||
      e.event === "debate.round" ||
      e.event === "risk.assessment",
  );

  const teams = [...new Set(PIPELINE.map((p) => p.team))];

  return (
    <div className="flex flex-col gap-5">
      <div className="glass flex flex-wrap items-center gap-4 px-5 py-3">
        <h1 className="font-display text-xl">Command Center</h1>
        <span
          className="text-xs font-semibold uppercase tracking-wider"
          style={{
            color: failed
              ? "var(--loss)"
              : completed
                ? "var(--gain)"
                : "var(--gold)",
          }}
        >
          {failed ? "failed" : completed ? "completed" : running ? "● running" : "connecting…"}
        </span>
        {started ? (
          <span className="text-xs font-mono" style={{ color: "var(--ink-3)" }}>
            {String((started.config as Record<string, unknown>)?.provider)} ·{" "}
            {String((started.config as Record<string, unknown>)?.deep_think_llm)}
          </span>
        ) : null}
        {completed ? (
          <span className="ml-auto text-xs font-mono" style={{ color: "var(--ink-2)" }}>
            {((completed.duration_ms as number) / 1000).toFixed(1)}s · $
            {String(completed.total_cost_usd)}
          </span>
        ) : null}
        {!connected && running && (
          <span className="text-xs" style={{ color: "var(--ink-3)" }}>
            reconnecting…
          </span>
        )}
      </div>

      <div className="glass grid grid-cols-2 gap-4 p-4 sm:grid-cols-5">
        {teams.map((team) => (
          <div key={team} className="flex flex-col gap-1.5">
            <div
              className="text-[10px] font-semibold uppercase tracking-widest"
              style={{ color: "var(--ink-3)" }}
            >
              {team}
            </div>
            {PIPELINE.filter((p) => p.team === team).map((p) => {
              const s = agentState[p.agent];
              return (
                <div
                  key={p.agent}
                  className="glass px-2.5 py-1.5 text-xs"
                  style={{
                    borderColor: s === "active" ? "var(--gold)" : "var(--border)",
                    opacity: s === "pending" ? 0.55 : 1,
                  }}
                >
                  <span
                    style={{
                      color:
                        s === "done"
                          ? "var(--gain)"
                          : s === "active"
                            ? "var(--gold)"
                            : "var(--ink-3)",
                    }}
                  >
                    {s === "done" ? "✓ " : s === "active" ? "◐ " : "○ "}
                  </span>
                  {p.label}
                </div>
              );
            })}
          </div>
        ))}
      </div>

      <div
        ref={logRef}
        className="glass h-64 overflow-y-auto p-4 text-sm leading-relaxed"
      >
        {reasoning.length === 0 && (
          <p style={{ color: "var(--ink-3)" }}>Waiting for the first agent…</p>
        )}
        {reasoning.map((ev) => (
          <div key={ev.seq} className="mb-2">
            {ev.event === "agent.reasoning" && (
              <p>
                <span
                  className="mr-2 text-[10px] font-bold uppercase tracking-wider"
                  style={{ color: "var(--steel)" }}
                >
                  {String(ev.data.agent)}
                </span>
                <span style={{ color: "var(--ink-2)" }}>{String(ev.data.delta)}</span>
              </p>
            )}
            {ev.event === "debate.round" && (
              <div
                className="my-2 border-l-2 pl-3"
                style={{ borderColor: "var(--gold)" }}
              >
                <p className="text-[10px] font-bold uppercase tracking-wider" style={{ color: "var(--gold)" }}>
                  Debate — round {String(ev.data.round)} of {String(ev.data.of)}
                </p>
                <p style={{ color: "var(--gain)" }}>🐂 {String(ev.data.bull_summary)}</p>
                <p style={{ color: "var(--loss)" }}>🐻 {String(ev.data.bear_summary)}</p>
              </div>
            )}
            {ev.event === "risk.assessment" && (
              <p style={{ color: "var(--ink-2)" }}>
                <span
                  className="mr-2 text-[10px] font-bold uppercase tracking-wider"
                  style={{ color: "var(--steel)" }}
                >
                  risk
                </span>
                volatility {String(ev.data.volatility)} · liquidity {String(ev.data.liquidity)} ·{" "}
                {String(ev.data.verdict)}
              </p>
            )}
          </div>
        ))}
      </div>

      {decision ? (
        <div
          className="glass border-l-4 p-5"
          style={{ borderLeftColor: "var(--gold)" }}
        >
          <div className="flex flex-wrap items-baseline gap-4">
            <span className="font-display text-2xl font-semibold">
              {ACTION_LABEL[String(decision.action)] ?? String(decision.action)}
            </span>
            <span className="text-lg" style={{ color: "var(--gold)" }}>
              {"★".repeat(Number(decision.rating))}
              <span style={{ color: "var(--border)" }}>
                {"★".repeat(5 - Number(decision.rating))}
              </span>
            </span>
            <span className="font-mono text-sm" style={{ color: "var(--ink-2)" }}>
              {Math.round(Number(decision.confidence) * 100)}% confidence ·{" "}
              {String(decision.horizon)}
            </span>
          </div>
          <p className="mt-2 text-sm" style={{ color: "var(--ink-2)" }}>
            {String(decision.thesis_summary)}
          </p>
          {Array.isArray(decision.key_risks) && (
            <p className="mt-1 text-xs" style={{ color: "var(--ink-3)" }}>
              Key risks: {(decision.key_risks as string[]).join(" · ")}
            </p>
          )}
        </div>
      ) : null}

      {failed ? (
        <div className="glass p-5 text-sm" style={{ color: "var(--loss)" }}>
          Analysis failed: {String(failed.message)}
        </div>
      ) : null}
    </div>
  );
}
