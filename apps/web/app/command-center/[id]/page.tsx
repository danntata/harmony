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
  const proposal = find("trade.proposal")?.trader as Record<string, unknown> | undefined;
  const risk = find("risk.assessment");
  const verdict = find("debate.verdict");
  const running = events.length > 0 && !completed && !failed;

  const liveCost = useMemo(
    () => events.filter((e) => e.event === "agent.completed")
      .reduce((s, e) => s + (Number(e.data.cost_usd) || 0), 0),
    [events],
  );

  const debateRounds = events.filter((e) => e.event === "debate.round");
  const reasoning = events.filter((e) => e.event === "agent.reasoning");
  const doneCount = Object.values(agentState).filter((s) => s === "done").length;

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

      {/* ---------- Verdict ---------- */}
      {decision ? (
        <section className="card card--raised card--accent" aria-labelledby="verdict-h">
          <div className="card__head">
            <div>
              <p className="label label--accent">The verdict</p>
              <h2 className="card__title mt-1" id="verdict-h">
                {ACTION_LABEL[String(decision.action)] ?? String(decision.action ?? "—")}
              </h2>
            </div>
            <span className={`pill pill--${actionTone(String(decision.action))}`}>
              Rating {String(decision.rating ?? "—")}/5
            </span>
          </div>

          <div className="stat-head">
            <div className="stat">
              <p className="label">Confidence</p>
              <p className="stat__value stat__value--hero">
                {confidence != null ? `${Math.round(confidence * 100)}%` : "—"}
              </p>
              {confidence != null ? (
                <div
                  className="meter mt-2"
                  role="meter"
                  aria-valuenow={Math.round(confidence * 100)}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label="Model confidence"
                >
                  <div className="meter__fill" style={{ ["--fill" as string]: confidence }} />
                </div>
              ) : null}
            </div>
            <dl className="stat-head__aside col gap-3 tr">
              <div>
                <dt className="label">Horizon</dt>
                <dd className="num t-lg w-600 mt-1">{String(decision.horizon ?? "—")}</dd>
              </div>
              <div>
                <dt className="label">Run cost</dt>
                <dd className="num t-lg w-600 mt-1">
                  ${(Number(completed?.total_cost_usd) || liveCost).toFixed(4)}
                </dd>
              </div>
            </dl>
          </div>

          {decision.thesis_summary ? (
            <>
              <div className="card__divider" />
              <p className="t-md muted">{String(decision.thesis_summary)}</p>
            </>
          ) : null}

          {Array.isArray(decision.key_risks) && decision.key_risks.length ? (
            <div className="row row--wrap gap-2 mt-4">
              {(decision.key_risks as string[]).map((r) => (
                <span className="pill pill--warn" key={r}>{r}</span>
              ))}
            </div>
          ) : null}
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

      {/* ---------- How the system thought ---------- */}
      <section className="grid g-12" aria-labelledby="chain-h">
        <div className="card col-5">
          <div className="card__head">
            <h2 className="card__title" id="chain-h">How the system thought</h2>
            <span className="t-2xs dim">{doneCount}/{PIPELINE.length}</span>
          </div>

          <div className="chain">
            {TEAMS.map((team) => {
              const members = PIPELINE.filter((p) => p.team === team);
              const states = members.map((m) => agentState[m.agent]);
              const teamState: AgentState = states.every((s) => s === "done")
                ? "done"
                : states.some((s) => s === "active" || s === "done")
                  ? "active"
                  : "pending";
              return (
                <div className="chain__step" key={team}>
                  <span
                    className={`chain__dot ${
                      teamState === "done" ? "chain__dot--done"
                        : teamState === "active" ? "chain__dot--active" : ""
                    }`}
                    aria-hidden="true"
                  />
                  <div className="chain__body">
                    <p className="chain__meta">
                      {team}
                      {teamState === "active" ? (
                        <span className="thinking" aria-label="Working">
                          <span /><span /><span />
                        </span>
                      ) : null}
                    </p>
                    <div className="row row--wrap gap-1 mt-1">
                      {members.map((m) => (
                        <span
                          key={m.agent}
                          className={`pill ${
                            agentState[m.agent] === "done" ? "pill--gain"
                              : agentState[m.agent] === "active" ? "pill--accent" : "pill--outline"
                          }`}
                        >
                          {m.label}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Live reasoning */}
        <div className="card col-7">
          <div className="card__head">
            <h2 className="card__title">The reasoning</h2>
            {running ? <span className="live">Live</span> : null}
          </div>

          {reasoning.length === 0 && debateRounds.length === 0 ? (
            <div className="empty">
              <p className="empty__title">
                {completed ? "Reasoning was compacted" : "Nothing streamed yet"}
              </p>
              <p className="empty__body">
                {completed
                  ? "Streaming deltas older than the retention window are dropped; the summaries and the verdict remain."
                  : "The agents’ working notes appear here as they think."}
              </p>
            </div>
          ) : (
            <div
              ref={logRef}
              className="scroll-y max-h-72"
              style={{ display: "flex", flexDirection: "column", gap: "var(--sp-2)" }}
            >
              {events
                .filter((e) =>
                  ["agent.reasoning", "agent.completed", "debate.round"].includes(e.event),
                )
                .map((e) => {
                  /* Payload shapes differ per event and are NOT interchangeable:
                     agent.reasoning carries `delta`, agent.completed carries
                     `summary`, and debate.round carries a bull/bear pair with
                     `round` and `of`. Guessing a common key silently rendered
                     every debate round as an ellipsis. */
                  if (e.event === "debate.round") {
                    return (
                      <div key={e.seq} className="card card--inset" style={{ padding: "var(--sp-3)" }}>
                        <p className="label">
                          Debate · round {String(e.data.round ?? "?")} of{" "}
                          {String(e.data.of ?? "?")}
                        </p>
                        <p className="t-sm mt-2">
                          <span className="pill pill--gain">Bull</span>{" "}
                          <span className="muted">{String(e.data.bull_summary ?? "—")}</span>
                        </p>
                        <p className="t-sm mt-2">
                          <span className="pill pill--loss">Bear</span>{" "}
                          <span className="muted">{String(e.data.bear_summary ?? "—")}</span>
                        </p>
                      </div>
                    );
                  }
                  const body = String(e.data.delta ?? e.data.summary ?? "").trim();
                  if (!body) return null;
                  return (
                    <div key={e.seq} className="msg msg--agent">
                      <span className="msg__avatar" aria-hidden="true">
                        {String(e.data.agent ?? "•").slice(0, 1).toUpperCase()}
                      </span>
                      <div className="msg__bubble">
                        <p className="msg__meta">{String(e.data.agent ?? e.event)}</p>
                        <p className="msg__text">{body.slice(0, 600)}</p>
                      </div>
                    </div>
                  );
                })}
            </div>
          )}
        </div>
      </section>

      {/* ---------- Debate verdict + proposal ---------- */}
      {verdict || proposal || risk ? (
        <section className="grid g-12" aria-label="Debate and proposal">
          {verdict ? (
            <div className="card col-6">
              <div className="card__head">
                <h2 className="card__title">Bull vs. bear</h2>
                <span className="pill pill--accent">Research Mgr</span>
              </div>
              {/* debate.verdict carries the research manager's ruling under
                  `research_manager` — there is no winner/rationale pair. */}
              <p className="t-md muted">{String(verdict.research_manager ?? "—")}</p>
            </div>
          ) : null}

          {proposal ? (
            <div className="card col-6">
              <div className="card__head">
                <h2 className="card__title">The proposal</h2>
              </div>
              <dl className="dl">
                {Object.entries(proposal)
                  .filter(([, v]) => v != null && typeof v !== "object")
                  .slice(0, 8)
                  .map(([k, v]) => (
                    <div className="dl__row" key={k}>
                      <dt>{k.replace(/_/g, " ")}</dt>
                      <dd className="num">{String(v)}</dd>
                    </div>
                  ))}
              </dl>
            </div>
          ) : null}
        </section>
      ) : null}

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
