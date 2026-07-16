"use client";

import { motion, useReducedMotion } from "framer-motion";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import Disclaimer from "../../../components/Disclaimer";
import { authFetch, eventsUrl, getToken } from "../../../lib/auth";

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
type AgentState = "pending" | "active" | "done";

const PIPELINE: { agent: string; label: string; team: string }[] = [
  { agent: "fundamentals", label: "Fundamentals", team: "Analysts" },
  { agent: "sentiment", label: "Sentiment", team: "Analysts" },
  { agent: "news", label: "News", team: "Analysts" },
  { agent: "technical", label: "Technical", team: "Analysts" },
  { agent: "bull", label: "Bull", team: "Debate" },
  { agent: "bear", label: "Bear", team: "Debate" },
  { agent: "research_manager", label: "Research Mgr", team: "Debate" },
  { agent: "trader", label: "Trader", team: "Trader" },
  { agent: "risk_aggressive", label: "Aggressive", team: "Risk" },
  { agent: "risk_neutral", label: "Neutral", team: "Risk" },
  { agent: "risk_conservative", label: "Conservative", team: "Risk" },
  { agent: "portfolio_manager", label: "Portfolio Mgr", team: "PM" },
];

const TEAMS = ["Analysts", "Debate", "Trader", "Risk", "PM"];

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD",
  sell: "SELL", strong_sell: "STRONG SELL",
};

type AnalysisMeta = {
  ticker: string;
  trade_date: string;
  timeframe?: string;
  as_of_at?: string | null;
  source?: string;
  config_snapshot?: { max_debate_rounds?: number };
};

function ConfidenceDial({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const angle = Math.PI * (1 - value);
  const x = 42 + 34 * Math.cos(angle);
  const y = 52 - 34 * Math.sin(angle);
  const large = value > 0.5 ? 1 : 0;
  return (
    <svg viewBox="0 0 84 60" className="w-24" role="img" aria-label={`Confidence ${pct}%`}>
      <path d="M8,52 A34 34 0 0 1 76,52" fill="none" stroke="var(--border)" strokeWidth="7" strokeLinecap="round" />
      <path d={`M8,52 A34 34 0 0 ${large} ${x},${y}`} fill="none" stroke="var(--gold)" strokeWidth="7" strokeLinecap="round" />
      <text x="42" y="46" textAnchor="middle" fill="var(--ink)" fontSize="15" fontWeight="600" fontFamily="monospace">
        {pct}%
      </text>
      <text x="42" y="57" textAnchor="middle" fill="var(--ink-3)" fontSize="7" letterSpacing="1">
        CONFIDENCE
      </text>
    </svg>
  );
}

function AgentNode({ label, state }: { label: string; state: AgentState }) {
  const reduced = useReducedMotion();
  return (
    <div
      className="glass flex items-center gap-2 px-2.5 py-1.5 text-xs"
      style={{
        borderColor: state === "active" ? "var(--gold)" : "var(--border)",
        opacity: state === "pending" ? 0.55 : 1,
      }}
    >
      {state === "active" && !reduced ? (
        <motion.span
          className="inline-block h-2 w-2 rounded-full"
          style={{ background: "var(--gold)" }}
          animate={{ opacity: [1, 0.3, 1], scale: [1, 0.8, 1] }}
          transition={{ repeat: Infinity, duration: 1.6 }}
        />
      ) : (
        <span
          className="inline-block h-2 w-2 rounded-full"
          style={{
            background:
              state === "done" ? "var(--gain)" : state === "active" ? "var(--gold)" : "var(--border)",
          }}
        />
      )}
      {label}
      {state === "done" && <span style={{ color: "var(--gain)" }}>✓</span>}
    </div>
  );
}

export default function CommandCenter() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [meta, setMeta] = useState<AnalysisMeta | null>(null);
  const [history, setHistory] = useState<{ id: string; created_at: string; status: string }[]>([]);
  const [connected, setConnected] = useState(false);
  const [rerunBusy, setRerunBusy] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();

  useEffect(() => {
    if (!id) return;
    if (!getToken()) {
      router.push("/login");
      return;
    }
    authFetch(`/v1/analyses/${id}`)
      .then((r) => r.json())
      .then((m: AnalysisMeta) => {
        setMeta(m);
        return authFetch(`/v1/analyses?limit=100`).then((r) => r.json());
      })
      .then((d) => setHistory((d.items ?? []).slice(0, 8)))
      .catch(() => {});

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
        setEvents((prev) => (prev.some((p) => p.seq === ev.seq) ? prev : [...prev, ev]));
        if (type.startsWith("analysis.") && type !== "analysis.started") es.close();
      });
    }
    return () => es.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [events]);

  const agentState = useMemo(() => {
    const state: Record<string, AgentState> = {};
    for (const p of PIPELINE) state[p.agent] = "pending";
    for (const ev of events) {
      const agent = ev.data.agent as string | undefined;
      if (ev.event === "agent.started" && agent && agent in state) state[agent] = "active";
      if (ev.event === "agent.completed" && agent && agent in state) state[agent] = "done";
    }
    return state;
  }, [events]);

  const find = (type: string) => events.find((e) => e.event === type)?.data;
  const decision = find("decision.final");
  const completed = find("analysis.completed");
  const failed = find("analysis.failed");
  const started = find("analysis.started");
  const proposal = find("trade.proposal")?.trader as Record<string, unknown> | undefined;
  const risk = find("risk.assessment");
  const running = events.length > 0 && !completed && !failed;

  const liveCost = useMemo(
    () =>
      events
        .filter((e) => e.event === "agent.completed")
        .reduce((sum, e) => sum + (Number(e.data.cost_usd) || 0), 0),
    [events],
  );

  const debateRounds = events.filter((e) => e.event === "debate.round");
  const reasoning = events.filter((e) => e.event === "agent.reasoning");

  async function rerun(rounds: number) {
    if (!meta) return;
    setRerunBusy(true);
    const res = await authFetch(`/v1/analyses`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: meta.ticker, max_debate_rounds: rounds }),
    });
    if (res.ok) {
      const { id: newId } = await res.json();
      window.location.href = `/command-center/${newId}`;
    } else setRerunBusy(false);
  }

  const cfg = (started?.config ?? {}) as Record<string, unknown>;

  return (
    <div className="flex flex-col gap-5">
      {/* ── header ─────────────────────────────────────── */}
      <div className="glass flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
        <h1 className="font-display text-xl font-semibold">
          {meta?.ticker ?? "…"}
          <span className="ml-2 text-sm font-normal" style={{ color: "var(--ink-3)" }}>
            {meta?.timeframe && meta.timeframe !== "1d"
              ? `${meta.timeframe.toUpperCase()} · candle ${meta.as_of_at ? new Date(meta.as_of_at).toISOString().slice(5, 16).replace("T", " ") + " UTC" : ""}`
              : meta?.trade_date}
            {meta?.source === "auto" && " · scheduled"}
          </span>
        </h1>
        <span
          className="text-xs font-semibold uppercase tracking-wider"
          style={{ color: failed ? "var(--loss)" : completed ? "var(--gain)" : "var(--gold)" }}
        >
          {failed ? "failed" : completed ? "completed" : running ? "● running" : "connecting…"}
        </span>
        {started ? (
          <span className="hidden font-mono text-xs sm:inline" style={{ color: "var(--ink-3)" }}>
            {String(cfg.provider)} · {String(cfg.deep_think_llm)} · {String(cfg.max_debate_rounds)} rounds
          </span>
        ) : null}
        <span className="ml-auto flex items-center gap-3">
          {liveCost > 0 && (
            <motion.span
              key={liveCost}
              initial={{ opacity: 0.4 }}
              animate={{ opacity: 1 }}
              className="font-mono text-sm"
              style={{ color: "var(--ink-2)" }}
            >
              ${liveCost.toFixed(2)}
            </motion.span>
          )}
          {completed ? (
            <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>
              {(Number(completed.duration_ms) / 1000).toFixed(1)}s
            </span>
          ) : null}
          {!connected && running && (
            <span className="text-xs" style={{ color: "var(--ink-3)" }}>
              reconnecting…
            </span>
          )}
        </span>
      </div>

      {/* ── pipeline ───────────────────────────────────── */}
      <div className="glass grid grid-cols-1 gap-4 p-4 sm:grid-cols-5">
        {TEAMS.map((team, i) => (
          <div key={team} className="flex flex-col gap-1.5">
            <div className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
              {i + 1} · {team}
            </div>
            {PIPELINE.filter((p) => p.team === team).map((p) => (
              <AgentNode key={p.agent} label={p.label} state={agentState[p.agent]} />
            ))}
          </div>
        ))}
      </div>

      {/* ── live reasoning + debate ─────────────────────── */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div ref={logRef} className="glass h-64 overflow-y-auto p-4 text-sm leading-relaxed" aria-live="polite">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Live reasoning
          </h2>
          {reasoning.length === 0 && (
            <p style={{ color: "var(--ink-3)" }}>Waiting for the first agent…</p>
          )}
          {reasoning.map((ev) => (
            <p key={ev.seq} className="mb-1.5">
              <span className="mr-2 text-[10px] font-bold uppercase tracking-wider" style={{ color: "var(--steel)" }}>
                {String(ev.data.agent)}
              </span>
              <span style={{ color: "var(--ink-2)" }}>{String(ev.data.delta)}</span>
            </p>
          ))}
        </div>

        <div className="glass h-64 overflow-y-auto p-4">
          <h2 className="mb-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Bull vs Bear
          </h2>
          {debateRounds.length === 0 && (
            <p className="text-sm" style={{ color: "var(--ink-3)" }}>
              The researchers debate after the analysts report.
            </p>
          )}
          {debateRounds.map((ev) => (
            <div key={ev.seq} className="mb-3">
              <p className="mb-1 text-[10px] font-bold uppercase tracking-wider" style={{ color: "var(--gold)" }}>
                round {String(ev.data.round)} / {String(ev.data.of)}
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div className="rounded-lg border-l-2 pl-2 text-sm" style={{ borderColor: "var(--gain)", color: "var(--ink-2)" }}>
                  <b style={{ color: "var(--gain)" }}>Bull</b> {String(ev.data.bull_summary)}
                </div>
                <div className="rounded-lg border-l-2 pl-2 text-sm" style={{ borderColor: "var(--loss)", color: "var(--ink-2)" }}>
                  <b style={{ color: "var(--loss)" }}>Bear</b> {String(ev.data.bear_summary)}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ── decision panel ─────────────────────────────── */}
      {decision ? (
        <motion.div
          initial={reduced ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          className="glass border-l-4 p-5"
          style={{ borderLeftColor: "var(--gold)" }}
        >
          <div className="flex flex-wrap items-center gap-5">
            <div>
              <div className="font-display text-3xl font-semibold">
                {ACTION_LABEL[String(decision.action)] ?? String(decision.action ?? "—")}
              </div>
              {decision.rating ? (
                <div className="text-lg" style={{ color: "var(--gold)" }}>
                  {"★".repeat(Number(decision.rating))}
                  <span style={{ color: "var(--border)" }}>{"★".repeat(5 - Number(decision.rating))}</span>
                </div>
              ) : null}
            </div>
            {decision.confidence != null && <ConfidenceDial value={Number(decision.confidence)} />}
            <div className="min-w-48 flex-1 text-sm" style={{ color: "var(--ink-2)" }}>
              {String(decision.thesis_summary ?? decision.raw ?? "")}
              {Array.isArray(decision.key_risks) && decision.key_risks.length > 0 && (
                <p className="mt-1 text-xs" style={{ color: "var(--ink-3)" }}>
                  Key risks: {(decision.key_risks as string[]).join(" · ")}
                  {decision.horizon ? ` · horizon ${decision.horizon}` : ""}
                </p>
              )}
            </div>
          </div>
          {(proposal || risk) && (
            <div className="mt-4 grid grid-cols-1 gap-3 border-t pt-3 sm:grid-cols-2" style={{ borderColor: "var(--border)" }}>
              {proposal && (
                <div className="text-xs" style={{ color: "var(--ink-2)" }}>
                  <b className="uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>Trader proposal</b>
                  <p className="font-mono mt-1">
                    {String(proposal.direction ?? "")} {proposal.magnitude_pct ? `· size ${proposal.magnitude_pct}%` : ""}
                    {Array.isArray(proposal.entry_zone) ? ` · entry ${proposal.entry_zone[0]}–${proposal.entry_zone[1]}` : ""}
                    {proposal.stop_loss ? ` · stop ${proposal.stop_loss}` : ""}
                    {proposal.take_profit ? ` · target ${proposal.take_profit}` : ""}
                  </p>
                  {proposal.raw ? <p className="mt-1">{String(proposal.raw).slice(0, 300)}</p> : null}
                </div>
              )}
              {risk && (
                <div className="text-xs" style={{ color: "var(--ink-2)" }}>
                  <b className="uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>Risk team</b>
                  <p className="mt-1">
                    {["volatility", "liquidity", "exposure", "verdict"]
                      .filter((k) => risk[k])
                      .map((k) => `${k}: ${risk[k]}`)
                      .join(" · ")}
                  </p>
                </div>
              )}
            </div>
          )}
          {meta && (
            <a href={`/research/${meta.ticker}`} className="mt-3 inline-block text-sm underline" style={{ color: "var(--steel)" }}>
              View full research memo →
            </a>
          )}
        </motion.div>
      ) : null}

      {failed ? (
        <div className="glass p-5 text-sm" style={{ color: "var(--loss)" }}>
          <b>Analysis failed:</b> {String(failed.message)}
        </div>
      ) : null}

      {/* ── re-run controls ────────────────────────────── */}
      {(completed || failed) && meta && (
        <div className="glass flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
          <span style={{ color: "var(--ink-2)" }}>Run {meta.ticker} again with</span>
          {[1, 2, 3].map((n) => (
            <button
              key={n}
              type="button"
              disabled={rerunBusy}
              onClick={() => rerun(n)}
              className="rounded-xl px-3 py-1 text-xs font-semibold disabled:opacity-50"
              style={{ background: "var(--steel)", color: "var(--ground)" }}
            >
              {n} round{n > 1 ? "s" : ""}
            </button>
          ))}
          <span className="text-xs" style={{ color: "var(--ink-3)" }}>
            deeper debate = higher conviction, higher cost
          </span>
        </div>
      )}

      {history.length > 1 && (
        <section>
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            Recent runs
          </h2>
          <div className="flex flex-wrap gap-2">
            {history.map((h) => (
              <a
                key={h.id}
                href={`/command-center/${h.id}`}
                className="glass px-3 py-1.5 text-xs hover:opacity-80"
                style={{ color: h.id === id ? "var(--gold)" : "var(--ink-2)" }}
              >
                {new Date(h.created_at).toLocaleTimeString()} · {h.status}
              </a>
            ))}
          </div>
        </section>
      )}

      <Disclaimer />
    </div>
  );
}
