"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { relTime } from "../../lib/format";
import Tearsheet, { type BacktestResult } from "../../components/harmony/Tearsheet";

/* Strategy Studio — describe a strategy in plain English and refine it in
   conversation. Each turn re-extracts the accumulated description, so "make
   the stop tighter" changes the same strategy rather than starting a new one.

   Absorbs the former Strategy Hub (saved specs) and Lab (backtests) as tabs:
   they are the same object at three stages — described, saved, tested. */

type Turn = { role: "user" | "agent"; body: string; spec: Spec | null; at: string };
type Spec = Record<string, unknown>;
type Conversation = {
  id: string; title: string; turns: Turn[]; spec: Spec;
  spec_id: string | null; created_at: string; updated_at: string;
};
type SavedSpec = {
  id: string; title: string; summary: string; needs_review: boolean;
  version: number; created_at: string;
};

const SUGGESTIONS = [
  "Buy gold on a 20-period breakout, 4h, with a 6% stop",
  "Short EURUSD into London when the Asian range breaks down",
  "Mean reversion on NVDA after three consecutive down days",
  "Only trade the New York session, 2R minimum",
];

type Backtest = {
  id: string; strategy_name: string | null; status: string; progress: number;
  estimated_cost_usd: number | null; error: string | null;
  created_at: string; result?: BacktestResult;
};

const TABS = ["studio", "saved"] as const;
type Tab = (typeof TABS)[number];

function SpecSheet({ spec }: { spec: Spec }) {
  const rows: [string, string][] = [];
  const push = (k: string, v: unknown) => {
    if (v == null || v === "" || (Array.isArray(v) && v.length === 0)) return;
    rows.push([k, Array.isArray(v) ? v.join(", ") : String(v)]);
  };
  push("Entry logic", spec.entry_logic);
  push("Confirmation", spec.confirmation);
  push("Direction bias", spec.direction_bias);
  push("Asset classes", spec.applicable_classes);
  push("Sessions", spec.applicable_sessions);
  push("R target", spec.rr_target);
  push("Key levels", (spec.key_levels as unknown[])?.length);
  push("Extraction", spec.extraction_mode);

  if (rows.length === 0) {
    return (
      <p className="t-sm dim">
        Nothing concrete extracted yet — describe entries, exits or sessions.
      </p>
    );
  }
  return (
    <dl className="dl">
      {rows.map(([k, v]) => (
        <div className="dl__row" key={k}>
          <dt>{k}</dt>
          <dd className="num">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function StrategyStudio() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("studio");
  const [convos, setConvos] = useState<Conversation[] | null>(null);
  const [active, setActive] = useState<Conversation | null>(null);
  const [specs, setSpecs] = useState<SavedSpec[] | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const threadRef = useRef<HTMLDivElement>(null);

  // Backtest — the tearsheet the mockup shows needs a real run behind it.
  const [instruments, setInstruments] = useState("");
  const [bt, setBt] = useState<Backtest | null>(null);
  const [bts, setBts] = useState<Backtest[]>([]);
  const [estimate, setEstimate] = useState<{ engine_runs: number; estimated_cost_usd: number; over_ceiling: boolean; ceiling_usd: number } | null>(null);
  const [btBusy, setBtBusy] = useState(false);

  const load = useCallback(() => {
    authFetch("/v1/strategy-hub/conversations")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => {
        setConvos(d.items ?? []);
        setActive((cur) => cur ?? (d.items ?? [])[0] ?? null);
      })
      .catch(() => setConvos([]));
    authFetch("/v1/strategy-hub/specs")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setSpecs(d.items ?? []))
      .catch(() => setSpecs([]));
    authFetch("/v1/lab/backtests")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setBts(d.items ?? []))
      .catch(() => {});
    // Seed the instrument set from the watchlist — the desk already knows
    // what this principal follows, so make them type as little as possible.
    authFetch("/v1/watchlist")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => {
        const t = (d.items ?? []).map((i: { ticker: string }) => i.ticker).slice(0, 8);
        if (t.length) setInstruments((cur) => cur || t.join(", "));
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  useEffect(() => {
    threadRef.current?.scrollTo({ top: threadRef.current.scrollHeight });
  }, [active]);

  async function send(e?: React.FormEvent) {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      const url = active
        ? `/v1/strategy-hub/conversations/${active.id}/turns`
        : "/v1/strategy-hub/conversations";
      const res = await authFetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail ?? `The desk could not read that (${res.status}).`);
      }
      const convo: Conversation = await res.json();
      setActive(convo);
      setDraft("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }

  async function saveSpec() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(`/v1/strategy-hub/conversations/${active.id}/save`, {
        method: "POST",
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail ?? "Could not save this draft.");
      }
      setSaved("Saved. The scanner can now use this strategy.");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  /* Backtest: the Lab's existing contract — a Strategy (tickers + cadence)
     is what the simulator runs, so the conversation is materialised into one
     first. Cost is always estimated and confirmed before anything executes. */
  async function estimateRun() {
    const tickers = instruments.split(/[,\s]+/).map((t) => t.trim().toUpperCase()).filter(Boolean);
    if (!tickers.length || !active) return;
    setBtBusy(true);
    setError(null);
    try {
      const sres = await authFetch("/v1/lab/strategies", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: active.title.slice(0, 80),
          params: { tickers, cadence: "weekly", max_debate_rounds: 1, min_rating: 4 },
        }),
      });
      if (!sres.ok) throw new Error("Could not build a runnable strategy from this draft.");
      const strategy = await sres.json();

      const eres = await authFetch("/v1/lab/backtests/estimate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ strategy_id: strategy.id }),
      });
      if (!eres.ok) throw new Error("Could not estimate the cost of this run.");
      const est = await eres.json();
      setEstimate({ ...est, strategy_id: strategy.id });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Estimate failed");
    } finally {
      setBtBusy(false);
    }
  }

  async function confirmRun() {
    const est = estimate as (typeof estimate & { strategy_id?: string }) | null;
    if (!est?.strategy_id) return;
    setBtBusy(true);
    setError(null);
    try {
      const res = await authFetch("/v1/lab/backtests", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ strategy_id: est.strategy_id, confirm_cost: true }),
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail ?? "The desk refused the run.");
      }
      const created = await res.json();
      setEstimate(null);
      setBt(created);
      pollBacktest(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Run failed");
    } finally {
      setBtBusy(false);
    }
  }

  function pollBacktest(id: string) {
    const tick = async () => {
      const r = await authFetch(`/v1/lab/backtests/${id}`);
      if (!r.ok) return true;
      const b: Backtest = await r.json();
      setBt(b);
      if (["completed", "failed"].includes(b.status)) {
        authFetch("/v1/lab/backtests")
          .then((x) => (x.ok ? x.json() : { items: [] }))
          .then((d) => setBts(d.items ?? []))
          .catch(() => {});
        return true;
      }
      return false;
    };
    const t = setInterval(async () => { if (await tick()) clearInterval(t); }, 3000);
    tick();
  }

  async function openBacktest(id: string) {
    const r = await authFetch(`/v1/lab/backtests/${id}`);
    if (r.ok) setBt(await r.json());
  }

  function startNew() {
    setActive(null);
    setDraft("");
    setSaved(null);
    setError(null);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Intelligence</p>
          <h1 className="page-head__title mt-1">Strategy Studio</h1>
          <p className="page-head__sub">
            Describe a strategy in plain English. The desk reads it back, you
            correct it, and it becomes something the scanner can run.
          </p>
        </div>
        <div className="page-head__actions">
          <div className="segmented" role="group" aria-label="View">
            {TABS.map((t) => (
              <button
                key={t}
                type="button"
                className="segmented__btn"
                aria-pressed={tab === t}
                onClick={() => setTab(t)}
              >
                {t === "studio" ? "Studio" : `Saved${specs?.length ? ` (${specs.length})` : ""}`}
              </button>
            ))}
          </div>
        </div>
      </div>

      {tab === "studio" ? (
        <>
          {/* ---------- Composer ---------- */}
          <section className="card card--accent" aria-labelledby="composer-h">
            <div className="card__head">
              <h2 className="card__title" id="composer-h">
                {active ? "Refine it" : "Describe a strategy"}
              </h2>
              {active ? (
                <button type="button" className="btn btn--ghost btn--sm" onClick={startNew}>
                  Start a new one
                </button>
              ) : null}
            </div>

            <form className="composer" onSubmit={send}>
              <textarea
                className="composer__input"
                rows={3}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") send();
                }}
                placeholder={
                  active
                    ? "Tighten the stop to 4%. Only trade London."
                    : "Buy gold on a 20-period breakout, 4h, with a 6% stop…"
                }
                aria-label="Describe or refine the strategy"
              />
              <div className="composer__foot">
                <span className="t-2xs dim">
                  <span className="kbd">⌘</span> <span className="kbd">↵</span> to send
                </span>
                <button
                  type="submit"
                  className="btn btn--primary btn--sm"
                  disabled={busy || !draft.trim()}
                >
                  {busy ? "Reading…" : active ? "Refine" : "Interpret"}
                </button>
              </div>
            </form>

            {!active ? (
              <div className="row row--wrap gap-2 mt-3">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    className="chip"
                    onClick={() => setDraft(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
            ) : null}

            {error ? (
              <p className="t-sm mt-3">
                <span className="pill pill--loss">Not read</span>{" "}
                <span className="muted">{error}</span>
              </p>
            ) : null}
            {saved ? (
              <p className="t-sm mt-3">
                <span className="pill pill--gain">Saved</span>{" "}
                <span className="muted">{saved}</span>
              </p>
            ) : null}
          </section>

          {/* ---------- Conversation + spec ---------- */}
          {active ? (
            <>
            <section className="grid g-12" aria-label="Conversation and draft">
              <div className="card col-7">
                <div className="card__head">
                  <h2 className="card__title">Conversation</h2>
                  <span className="t-2xs dim">{relTime(active.updated_at)}</span>
                </div>
                <div
                  ref={threadRef}
                  className="thread scroll-y max-h-72"
                >
                  {active.turns.map((t, i) => (
                    <div key={i} className={`msg ${t.role === "user" ? "msg--user" : "msg--agent"}`}>
                      <span className="msg__avatar" aria-hidden="true">
                        {t.role === "user" ? "You"[0] : "H"}
                      </span>
                      <div className="msg__bubble">
                        <p className="msg__meta">
                          {t.role === "user" ? "You" : "Harmony"} · {relTime(t.at)}
                        </p>
                        <p className="msg__text">{t.body}</p>
                      </div>
                    </div>
                  ))}
                  {busy ? (
                    <div className="msg msg--agent">
                      <span className="msg__avatar" aria-hidden="true">H</span>
                      <div className="msg__bubble">
                        <span className="thinking" aria-label="Reading">
                          <span /><span /><span />
                        </span>
                      </div>
                    </div>
                  ) : null}
                </div>
              </div>

              <div className="card col-5">
                <div className="card__head">
                  <h2 className="card__title">The draft</h2>
                  {active.spec_id ? (
                    <span className="pill pill--gain">Saved</span>
                  ) : (
                    <span className="pill pill--outline">Unsaved</span>
                  )}
                </div>
                <SpecSheet spec={active.spec} />
                <div className="row gap-2 mt-4 row--wrap">
                  <button
                    type="button"
                    className="btn btn--primary btn--sm"
                    onClick={saveSpec}
                    disabled={busy}
                  >
                    Save as strategy
                  </button>
                  <a className="btn btn--ghost btn--sm" href="/autonomy">
                    Scan with it
                  </a>
                </div>
                <p className="t-2xs dim mt-3">
                  Saved strategies are marked for review — a human vets the
                  extraction before the scanner acts on it.
                </p>

                <div className="card__divider" />

                {/* Backtest — what turns a description into evidence. */}
                <p className="label mb-2">Test it</p>
                <div className="field">
                  <input
                    className="field__input"
                    value={instruments}
                    onChange={(e) => setInstruments(e.target.value.toUpperCase())}
                    placeholder="NVDA, AAPL, XAUUSD…"
                    aria-label="Instruments to backtest"
                  />
                </div>
                <p className="t-2xs dim mt-2">
                  Weekly rebalance, conviction ≥ 4★, against the benchmark.
                </p>

                {estimate ? (
                  <div className="card card--inset mt-3" style={{ padding: "var(--sp-3)" }}>
                    <p className="t-sm">
                      <span className="pill pill--warn">Confirm cost</span>{" "}
                      <span className="muted">
                        {estimate.engine_runs} engine runs ·{" "}
                        <b>${estimate.estimated_cost_usd}</b> (ceiling $
                        {estimate.ceiling_usd})
                      </span>
                    </p>
                    <div className="row gap-2 mt-3">
                      <button
                        type="button"
                        className="btn btn--primary btn--sm"
                        onClick={confirmRun}
                        disabled={btBusy || estimate.over_ceiling}
                      >
                        {btBusy ? "Starting…" : "Run the backtest"}
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        onClick={() => setEstimate(null)}
                      >
                        Cancel
                      </button>
                    </div>
                    {estimate.over_ceiling ? (
                      <p className="t-2xs mt-2" style={{ color: "var(--loss-text)" }}>
                        Over the spend ceiling — narrow the instrument set.
                      </p>
                    ) : null}
                  </div>
                ) : (
                  <button
                    type="button"
                    className="btn btn--secondary btn--sm mt-3"
                    onClick={estimateRun}
                    disabled={btBusy || !instruments.trim()}
                  >
                    {btBusy ? "Estimating…" : "Estimate a backtest"}
                  </button>
                )}
              </div>
            </section>

            {/* ---------- Tearsheet ---------- */}
            {bt && bt.status === "running" ? (
              <section className="card card--inset">
                <div className="row gap-3 row--between">
                  <span className="label">Backtesting…</span>
                  <span className="mono t-sm">{bt.progress}%</span>
                </div>
                <div className="meter mt-2" role="meter" aria-valuenow={bt.progress}
                     aria-valuemin={0} aria-valuemax={100} aria-label="Backtest progress">
                  <div className="meter__fill" style={{ ["--fill" as string]: bt.progress / 100 }} />
                </div>
              </section>
            ) : null}

            {bt && bt.status === "failed" ? (
              <section className="card card--inset">
                <p className="label">The backtest failed</p>
                <p className="t-md muted mt-2">{bt.error ?? "No reason recorded."}</p>
              </section>
            ) : null}

            {bt && bt.status === "completed" && bt.result ? (
              <Tearsheet
                title={bt.strategy_name ?? active.title}
                result={bt.result}
              />
            ) : null}

            {/* ---------- Next step ---------- */}
            {bt?.status === "completed" ? (
              <section className="card card--accent">
                <p className="label label--accent">Next step</p>
                <p className="t-md muted mt-2">
                  Save the strategy so the scanner can run it, then watch what it
                  produces on the Journey board before you act on anything.
                </p>
                <div className="row gap-2 mt-3">
                  <button type="button" className="btn btn--primary btn--sm" onClick={saveSpec}>
                    Save as strategy
                  </button>
                  <a className="btn btn--ghost btn--sm" href="/journey">Watch the pipeline</a>
                </div>
              </section>
            ) : null}

            {/* ---------- Recently built ---------- */}
            {bts.length ? (
              <section className="card card--flush">
                <div className="card__head">
                  <h2 className="card__title">Recently built</h2>
                  <span className="t-2xs dim">{bts.length}</span>
                </div>
                <div className="table-wrap table-wrap--scroll">
                  <table className="table">
                    <thead>
                      <tr>
                        <th scope="col">Strategy</th>
                        <th scope="col">State</th>
                        <th scope="col" className="tr">Cost</th>
                        <th scope="col" className="tr">When</th>
                      </tr>
                    </thead>
                    <tbody>
                      {bts.slice(0, 8).map((b) => (
                        <tr key={b.id}>
                          <td>
                            <button
                              type="button"
                              className="table__sym"
                              style={{ background: "none", border: 0, cursor: "pointer", color: "inherit" }}
                              onClick={() => openBacktest(b.id)}
                            >
                              {b.strategy_name ?? "Untitled"}
                            </button>
                          </td>
                          <td>
                            <span className={`pill pill--${
                              b.status === "completed" ? "gain"
                                : b.status === "failed" ? "loss" : "outline"
                            }`}>{b.status}</span>
                          </td>
                          <td className="num tr">
                            {b.estimated_cost_usd != null ? `$${b.estimated_cost_usd}` : "—"}
                          </td>
                          <td className="num tr">{relTime(b.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ) : null}
            </>
          ) : convos?.length ? (
            <section className="card card--flush" aria-labelledby="prev-h">
              <div className="card__head">
                <h2 className="card__title" id="prev-h">Earlier conversations</h2>
              </div>
              <div className="table-wrap table-wrap--scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Strategy</th>
                      <th scope="col" className="tr">Turns</th>
                      <th scope="col" className="tr">Updated</th>
                    </tr>
                  </thead>
                  <tbody>
                    {convos.map((c) => (
                      <tr key={c.id}>
                        <td>
                          <button
                            type="button"
                            className="table__sym"
                            style={{ background: "none", border: 0, cursor: "pointer", color: "inherit" }}
                            onClick={() => setActive(c)}
                          >
                            {c.title}
                          </button>{" "}
                          {c.spec_id ? <span className="table__sub">saved</span> : null}
                        </td>
                        <td className="num tr">{c.turns.length}</td>
                        <td className="num tr">{relTime(c.updated_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}
        </>
      ) : (
        /* ---------- Saved specs ---------- */
        <section className="card card--flush" aria-labelledby="saved-h">
          <div className="card__head">
            <h2 className="card__title" id="saved-h">Saved strategies</h2>
            <span className="t-2xs dim">the scanner runs these</span>
          </div>
          {specs?.length ? (
            <div className="table-wrap table-wrap--scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Strategy</th>
                    <th scope="col">State</th>
                    <th scope="col" className="tr">Version</th>
                    <th scope="col" className="tr">Created</th>
                  </tr>
                </thead>
                <tbody>
                  {specs.map((s) => (
                    <tr key={s.id}>
                      <td>
                        <span className="table__sym">{s.title}</span>{" "}
                        <span className="table__sub truncate">{s.summary?.slice(0, 60)}</span>
                      </td>
                      <td>
                        {s.needs_review ? (
                          <span className="pill pill--warn">Needs review</span>
                        ) : (
                          <span className="pill pill--gain">Vetted</span>
                        )}
                      </td>
                      <td className="num tr">v{s.version}</td>
                      <td className="num tr">{relTime(s.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty" style={{ padding: "var(--sp-8)" }}>
              <p className="empty__title">No saved strategies</p>
              <p className="empty__body">
                Describe one in the Studio and save the draft — the scanner
                only runs strategies you have vetted.
              </p>
            </div>
          )}
        </section>
      )}
    </>
  );
}
