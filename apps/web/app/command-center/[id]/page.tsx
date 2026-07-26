"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { authFetch, eventsUrl, getToken } from "../../../lib/auth";
import { relTime } from "../../../lib/format";

/* Command Center — one run, watched live.

   The stream contract is unchanged from the previous implementation: every
   event type is subscribed individually, replay is deduplicated by seq, and
   the connection closes on any terminal analysis.* event. Only the surface
   was rebuilt. */

const EVENT_TYPES = [
  "analysis.started", "checkpoint.resumed", "agent.started", "agent.reasoning",
  "agent.completed", "debate.round", "debate.verdict", "trade.proposal",
  "risk.assessment", "decision.final", "analysis.completed", "analysis.failed",
  "analysis.canceled",
] as const;

type StreamEvent = {
  seq: number; event: string; data: Record<string, unknown>;
  /** Server timestamp on replayed events; arrival time on live ones. */
  at: string;
};
type AgentState = "pending" | "active" | "done";

/* Which stage of the run each event belongs to — the pill on a chain step. */
const STAGE_OF: Record<string, string> = {
  "analysis.started": "Ingest",
  "agent.started": "Study",
  "agent.reasoning": "Reason",
  "agent.completed": "Report",
  "debate.round": "Debate",
  "debate.verdict": "Rule",
  "trade.proposal": "Propose",
  "risk.assessment": "Risk",
  "decision.final": "Decide",
  "analysis.completed": "Close",
  "analysis.failed": "Fail",
};

/* Agent hue modifiers from the design system, mapped onto our real teams so
   each specialist card is visually distinct AND carries its name. */
const AGENT_MOD: Record<string, string> = {
  fundamentals: "agent--macro",
  sentiment: "agent--sentiment",
  news: "agent--flow",
  technical: "agent--momentum",
  bull: "agent--momentum",
  bear: "agent--risk",
  research_manager: "agent--macro",
  trader: "agent--flow",
  risk_aggressive: "agent--risk",
  risk_neutral: "agent--risk",
  risk_conservative: "agent--risk",
  portfolio_manager: "agent--macro",
};

function clockOf(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "--:--:--"
    : d.toISOString().slice(11, 19);
}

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
  status?: string;
  config_snapshot?: { max_debate_rounds?: number };
};

function actionTone(action?: string): string {
  if (!action) return "neutral";
  if (action.includes("buy")) return "gain";
  if (action.includes("sell")) return "loss";
  return "neutral";
}

export default function CommandCenter() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [meta, setMeta] = useState<AnalysisMeta | null>(null);
  const [connected, setConnected] = useState(false);
  const [rerunBusy, setRerunBusy] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!id) return;
    if (!getToken()) { router.push("/login"); return; }

    authFetch(`/v1/analyses/${id}`)
      .then((r) => r.json())
      .then((m: AnalysisMeta) => setMeta(m))
      .catch(() => {});

    const es = new EventSource(eventsUrl(id));
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    for (const type of EVENT_TYPES) {
      es.addEventListener(type, (e) => {
        const msg = e as MessageEvent;
        const data = JSON.parse(msg.data);
        const ev: StreamEvent = {
          seq: Number(msg.lastEventId),
          event: type,
          data,
          // Replayed events carry the server's own timestamp; live ones are
          // happening now, so arrival time is the truth for them.
          at: typeof data._at === "string" ? data._at : new Date().toISOString(),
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
  const proposal = find("trade.proposal")?.trader as Record<string, unknown> | undefined;
  const risk = find("risk.assessment");
  const verdict = find("debate.verdict");
  /* debate.verdict.research_manager is a STRUCTURE (stance, conviction,
     bull_points, bear_points) — not prose. Stringifying it printed
     "[object Object]" on the page. */
  const ruling = (verdict?.research_manager ?? null) as
    | Record<string, unknown>
    | null;
  const running = events.length > 0 && !completed && !failed;

  const liveCost = useMemo(
    () => events.filter((e) => e.event === "agent.completed")
      .reduce((s, e) => s + (Number(e.data.cost_usd) || 0), 0),
    [events],
  );

  const debateRounds = events.filter((e) => e.event === "debate.round");
  const reasoning = events.filter((e) => e.event === "agent.reasoning");
  const doneCount = Object.values(agentState).filter((s) => s === "done").length;

  /* Specialist reports — one card per agent that filed. The mockup scores each
     agent out of ten; we have no such score, so the card carries what the desk
     actually measured (tokens, cost, latency) and the agent's own words as the
     quote. Inventing a score on a trading surface is exactly what decision 7
     rules out. */
  const reports = useMemo(
    () =>
      events
        .filter((e) => e.event === "agent.completed" && e.data.agent)
        .map((e) => ({
          agent: String(e.data.agent),
          summary: String(e.data.summary ?? ""),
          tokens: Number(e.data.tokens) || 0,
          cost: Number(e.data.cost_usd) || 0,
          latency: Number(e.data.latency_ms) || 0,
          at: e.at,
        })),
    [events],
  );

  const maxTokens = Math.max(1, ...reports.map((r) => r.tokens));

  /* The chain: every meaningful step in order. Reasoning deltas are excluded —
     there can be hundreds and they are the texture, not the structure. */
  const chain = useMemo(
    () => events.filter((e) => e.event !== "agent.reasoning"),
    [events],
  );

  /* Where the consensus landed, on a diverging sell→buy track. Confidence is
     the magnitude; the action supplies the side. */
  const consensus = useMemo(() => {
    if (!decision || decision.confidence == null) return null;
    const conf = Number(decision.confidence);
    const action = String(decision.action ?? "");
    const side = action.includes("sell") ? -1 : action.includes("buy") ? 1 : 0;
    // 0 = maximally bearish, 50 = neutral, 100 = maximally bullish
    return Math.round(50 + side * conf * 50);
  }, [decision]);

  async function rerun(rounds: number) {
    if (!meta) return;
    setRerunBusy(true);
    const res = await authFetch("/v1/analyses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: meta.ticker, max_debate_rounds: rounds }),
    });
    if (res.ok) {
      const { id: newId } = await res.json();
      window.location.href = `/command-center/${newId}`;
    } else setRerunBusy(false);
  }

  const confidence = decision?.confidence != null ? Number(decision.confidence) : null;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">
            <a href="/command-center">Command Center</a> · run
          </p>
          <h1 className="page-head__title mt-1">
            {meta?.ticker ?? "…"}{" "}
            <span className="t-lg dim">{meta?.timeframe ?? ""}</span>
          </h1>
          <p className="page-head__sub">
            {failed
              ? "The run failed before reaching a verdict."
              : completed
                ? "Verdict delivered. The full trail is below."
                : running
                  ? "Five teams are working. Reasoning streams in as it happens."
                  : "Loading the trail…"}
          </p>
        </div>
        <div className="page-head__actions">
          {running ? (
            <span className={`live ${connected ? "" : "live--stale"}`}>
              {connected ? "Streaming" : "Reconnecting"}
            </span>
          ) : failed ? (
            <span className="pill pill--loss">Failed</span>
          ) : completed ? (
            <span className="pill pill--gain">Complete</span>
          ) : null}
          {meta?.ticker ? (
            <a className="btn btn--secondary btn--sm" href={`/research/${meta.ticker}`}>
              Research
            </a>
          ) : null}
        </div>
      </div>

      {/* ---------- Consensus recommendation + the debate ---------- */}
      {decision ? (
        <section className="grid g-12" aria-labelledby="verdict-h">
          <div className="card card--raised card--accent col-7">
            <div className="card__head">
              <div>
                <p className="label label--accent">Consensus recommendation</p>
                <h2 className="card__title mt-1" id="verdict-h">
                  {ACTION_LABEL[String(decision.action)] ?? String(decision.action ?? "—")}
                </h2>
              </div>
              <span className={`pill pill--${actionTone(String(decision.action))}`}>
                Rating {String(decision.rating ?? "—")}/5
              </span>
            </div>

            <div className="grid g-3" style={{ gap: "var(--sp-4)" }}>
              <div className="stat">
                <p className="label">Verdict</p>
                <p className="stat__value stat__value--lg mt-1">
                  {ACTION_LABEL[String(decision.action)] ?? "—"}
                </p>
              </div>
              <div className="stat">
                <p className="label">Confidence</p>
                <p className="stat__value stat__value--lg mt-1">
                  {confidence != null ? `${Math.round(confidence * 100)}%` : "—"}
                </p>
              </div>
              <div className="stat">
                <p className="label">Hold horizon</p>
                <p className="stat__value stat__value--sm mt-1">
                  {String(decision.horizon ?? "—")}
                </p>
              </div>
            </div>

            <div className="card__divider" />

            {/* Where the consensus landed, on a diverging sell→buy track. */}
            <div className="scale">
              <div className="row row--between">
                <span className="label">Where the consensus landed</span>
                <span className="num t-2xs dim">
                  {consensus != null ? `${consensus} / 100` : "—"}
                </span>
              </div>
              <div className="scale__ticks">
                <span>Strong sell</span><span>Neutral</span><span>Strong buy</span>
              </div>
              <div className="scale__track">
                {consensus != null ? (
                  <span
                    className="scale__marker"
                    style={{ left: `${consensus}%` }}
                    role="meter"
                    aria-valuenow={consensus}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-label="Consensus position"
                  />
                ) : null}
              </div>
            </div>

            {decision.thesis_summary ? (
              <>
                <div className="card__divider" />
                <p className="t-md muted">{String(decision.thesis_summary)}</p>
              </>
            ) : null}

            <div className="row row--wrap gap-2 mt-4">
              <span className="pill pill--neutral">
                ${(Number(completed?.total_cost_usd) || liveCost).toFixed(4)} run cost
              </span>
              {Array.isArray(decision.key_risks)
                ? (decision.key_risks as string[]).map((r) => (
                    <span className="pill pill--warn" key={r}>{r}</span>
                  ))
                : null}
            </div>
          </div>

          {/* Bull vs. bear — the two sides, side by side, as the mockup has it */}
          <div className="card col-5">
            <div className="card__head">
              <h2 className="card__title">Bull vs. bear</h2>
              <span className="t-2xs dim">
                {debateRounds.length} round{debateRounds.length === 1 ? "" : "s"}
              </span>
            </div>

            {debateRounds.length === 0 ? (
              <div className="empty">
                <p className="empty__body">The debate has not started.</p>
              </div>
            ) : (
              <div className="col gap-3">
                {debateRounds.map((r) => (
                  <div key={r.seq} className="col gap-2">
                    <p className="label">Round {String(r.data.round ?? "?")}</p>
                    <div className="card card--inset" style={{ padding: "var(--sp-3)" }}>
                      <span className="pill pill--gain">Bull</span>
                      <p className="t-sm muted mt-2">{String(r.data.bull_summary ?? "—")}</p>
                    </div>
                    <div className="card card--inset" style={{ padding: "var(--sp-3)" }}>
                      <span className="pill pill--loss">Bear</span>
                      <p className="t-sm muted mt-2">{String(r.data.bear_summary ?? "—")}</p>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {ruling ? (
              <>
                <div className="card__divider" />
                <div className="row row--between row--baseline">
                  <p className="label label--accent">Research manager’s ruling</p>
                  <span className="row gap-2">
                    {ruling.stance ? (
                      <span
                        className={`pill pill--${
                          String(ruling.stance).includes("bull") ? "gain"
                            : String(ruling.stance).includes("bear") ? "loss" : "neutral"
                        }`}
                      >
                        {String(ruling.stance)}
                      </span>
                    ) : null}
                    {ruling.conviction != null ? (
                      <span className="pill pill--neutral">
                        {Math.round(Number(ruling.conviction) * 100)}% conviction
                      </span>
                    ) : null}
                  </span>
                </div>

                {/* The ruling is structured, not prose — show the points that
                    decided it rather than stringifying the object. */}
                <div className="grid g-2 gap-3 mt-3">
                  {([["bull_points", "For", "gain"], ["bear_points", "Against", "loss"]] as const)
                    .map(([key, title, tone]) => {
                      const pts = ruling[key];
                      if (!Array.isArray(pts) || pts.length === 0) return null;
                      return (
                        <div key={key}>
                          <span className={`pill pill--${tone}`}>{title}</span>
                          <ul className="col gap-1 mt-2">
                            {(pts as unknown[]).map((p, i) => (
                              <li className="t-sm muted" key={i}>· {String(p)}</li>
                            ))}
                          </ul>
                        </div>
                      );
                    })}
                </div>
              </>
            ) : null}
          </div>
        </section>
      ) : null}

      {failed ? (
        <section className="card card--inset" aria-label="Failure">
          <p className="label">The run failed</p>
          <p className="t-md muted mt-2">
            {String(failed.message ?? "The engine stopped before a verdict.")}
          </p>
          <button
            type="button"
            className="btn btn--secondary btn--sm mt-4"
            onClick={() => rerun(1)}
            disabled={rerunBusy}
          >
            {rerunBusy ? "Starting…" : "Run it again"}
          </button>
        </section>
      ) : null}
      {/* ---------- How the system thought + the specialists ---------- */}
      <section className="grid g-12" aria-labelledby="chain-h">
        <div className="card col-8">
          <div className="card__head">
            <h2 className="card__title" id="chain-h">How the system thought</h2>
            <span className="t-2xs dim">reasoning chain · top to bottom</span>
          </div>

          {chain.length === 0 ? (
            <div className="empty">
              <p className="empty__title">Nothing yet</p>
              <p className="empty__body">Each step appears here as it happens.</p>
            </div>
          ) : (
            <ol className="chain">
              {chain.map((e, i) => {
                const agent = e.data.agent ? String(e.data.agent) : null;
                /* Only ever render string fields here. Several payloads carry
                   structured objects (debate.verdict.research_manager, the
                   trader proposal), and String()-ing one prints
                   "[object Object]" into the chain. */
                const raw = e.data.summary ?? e.data.thesis_summary;
                const body = typeof raw === "string" ? raw.trim() : "";
                const isLast = i === chain.length - 1;
                const done = Boolean(completed || failed) || !isLast;
                return (
                  <li className="chain__step" key={e.seq}>
                    <span
                      className={`chain__dot ${
                        done ? "chain__dot--done" : "chain__dot--active"
                      }`}
                      aria-hidden="true"
                    >
                      {i + 1}
                    </span>
                    <div className="chain__meta">
                      <span className="num t-2xs dim">{clockOf(e.at)}</span>
                      <span className="pill pill--neutral">
                        {STAGE_OF[e.event] ?? e.event}
                      </span>
                      {agent ? <span className="agent__role">{agent.replace(/_/g, " ")}</span> : null}
                    </div>
                    {body ? <div className="chain__body">{body}</div> : null}
                    {e.event === "agent.completed" ? (
                      <div className="chain__foot">
                        {Number(e.data.tokens) || 0} tokens ·{" "}
                        ${(Number(e.data.cost_usd) || 0).toFixed(4)} ·{" "}
                        {Number(e.data.latency_ms) || 0}ms
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ol>
          )}

          {/* Raw reasoning deltas are the texture, not the structure — kept
              behind a disclosure so the chain stays readable. */}
          {reasoning.length ? (
            <details className="disclosure mt-4">
              <summary>
                <span className="disclosure__chev" aria-hidden="true">›</span>
                Raw reasoning ({reasoning.length} deltas)
              </summary>
              <div className="disclosure__panel scroll-y max-h-72" ref={logRef}>
                {reasoning.map((e) => (
                  <p className="t-xs muted" key={e.seq}>
                    <span className="mono dim">{String(e.data.agent ?? "")}</span>{" "}
                    {String(e.data.delta ?? "")}
                  </p>
                ))}
              </div>
            </details>
          ) : null}
        </div>

        {/* Specialist agents */}
        <div className="col-4 col gap-3">
          <div className="row row--between" style={{ padding: "0 var(--sp-1)" }}>
            <span className="label">Specialist agents</span>
            <span className="t-2xs dim">{doneCount}/{PIPELINE.length}</span>
          </div>

          {reports.length === 0 ? (
            <div className="card">
              <div className="empty">
                <p className="empty__body">No desk has filed yet.</p>
              </div>
            </div>
          ) : (
            reports.map((r) => (
              <article className={`agent ${AGENT_MOD[r.agent] ?? ""}`} key={`${r.agent}-${r.at}`}>
                <div className="agent__head">
                  <span className="agent__avatar" aria-hidden="true">
                    {r.agent.slice(0, 1).toUpperCase()}
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <h3 className="agent__name">{r.agent.replace(/_/g, " ")}</h3>
                    <p className="agent__role">
                      {r.latency}ms · ${r.cost.toFixed(4)}
                    </p>
                  </div>
                  <p className="agent__score nowrap">
                    <b>{(r.tokens / 1000).toFixed(1)}k</b> <span>tok</span>
                  </p>
                </div>
                <div
                  className="meter"
                  role="meter"
                  aria-valuenow={r.tokens}
                  aria-valuemin={0}
                  aria-valuemax={maxTokens}
                  aria-label={`${r.agent} tokens used`}
                >
                  <div
                    className="meter__fill"
                    style={{ ["--fill" as string]: r.tokens / maxTokens }}
                  />
                </div>
                {r.summary ? <p className="agent__quote">{r.summary}</p> : null}
              </article>
            ))
          )}
        </div>
      </section>
      {/* ---------- Re-run ---------- */}
      {meta && !running ? (
        <section className="card card--inset" aria-labelledby="rerun-h">
          <div className="card__head">
            <h2 className="card__title" id="rerun-h">Run it again</h2>
            <span className="t-2xs dim">
              {meta.as_of_at ? `anchored ${relTime(meta.as_of_at)}` : ""}
            </span>
          </div>
          <p className="t-sm muted">
            A deeper debate costs more and takes longer. One round is usually
            enough; three is for a contested name.
          </p>
          <div className="row gap-2 mt-3">
            {[1, 2, 3].map((n) => (
              <button
                key={n}
                type="button"
                className="btn btn--secondary btn--sm"
                onClick={() => rerun(n)}
                disabled={rerunBusy}
              >
                {n} round{n > 1 ? "s" : ""}
              </button>
            ))}
          </div>
        </section>
      ) : null}
    </>
  );
}
