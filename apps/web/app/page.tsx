"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../lib/auth";
import { money, pct, price, relTime, shortDate, signedMoney, tone } from "../lib/format";

/* Today — the triage surface. It answers one question: what needs you?

   Everything here is real. Where the desk has produced nothing yet, the card
   says so in its own words rather than showing an invented figure; on a
   trading surface a plausible fake number is worse than an empty one. */

type Dashboard = {
  portfolio: {
    total_value: number;
    day_pnl: number;
    day_pnl_pct: number | null;
    month_pct: number | null;
    risk: { sharpe: number | null; concentration_warning: boolean; top_position: { ticker: string; weight_pct: number } | null };
  } | null;
  ai_conviction: { ticker: string; rating: number; action: string; confidence?: number }[];
  divergences: { ticker: string; message: string }[];
  active_analyses: { id: string; ticker: string; status: string; current_node: string | null }[];
};

type Idea = {
  id: string;
  analysis_id: string;
  ticker: string;
  asset_class?: string;
  timeframe?: string;
  direction: string;
  rating: number;
  confidence: number | null;
  entry_low: number | null;
  entry_high: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  position_size_pct: number | null;
  price_at_signal: number | null;
  reasoning: string;
  created_at: string;
  operator_status: string | null;
  validation: { conviction_score: number | null; win_rate: number | null; status: string } | null;
};

type Earnings = {
  available: boolean;
  watchlist: { ticker: string; name: string; report_date: string }[];
  upcoming: { ticker: string; name: string; report_date: string }[];
};

function greeting(): string {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

export default function Today() {
  const router = useRouter();
  const [data, setData] = useState<Dashboard | null>(null);
  const [ideas, setIdeas] = useState<Idea[] | null>(null);
  const [earnings, setEarnings] = useState<Earnings | null>(null);
  const [hello, setHello] = useState("");

  // Time-of-day differs between server and client; resolve it after mount.
  useEffect(() => setHello(greeting()), []);

  const load = useCallback(() => {
    authFetch("/v1/dashboard").then((r) => (r.ok ? r.json() : null)).then(setData).catch(() => {});
    authFetch("/v1/ideas?status=active&limit=50")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setIdeas(d.items ?? []))
      .catch(() => setIdeas([]));
    authFetch("/v1/markets")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setEarnings(d?.earnings ?? null))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
    const t = setInterval(load, 30_000);
    return () => clearInterval(t);
  }, [load, router]);

  const p = data?.portfolio;

  // What actually needs a decision: an executable idea the operator has not
  // ruled on. Highest conviction first, falling back to the model's own
  // confidence when the quant desk has not weighed in yet.
  const awaiting = (ideas ?? [])
    .filter((i) => i.direction !== "watch" && !i.operator_status)
    .sort(
      (a, b) =>
        (b.validation?.conviction_score ?? b.confidence ?? 0) -
        (a.validation?.conviction_score ?? a.confidence ?? 0),
    );
  const top = awaiting[0];

  const catalysts = [
    ...(earnings?.watchlist ?? []).map((e) => ({ ...e, watched: true })),
    ...(earnings?.upcoming ?? [])
      .filter((u) => !(earnings?.watchlist ?? []).some((w) => w.ticker === u.ticker))
      .map((e) => ({ ...e, watched: false })),
  ].slice(0, 6);

  const loading = ideas === null && data === null;

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">{hello ? `${hello}` : " "}</p>
          <h1 className="page-head__title mt-1">
            {loading
              ? "Getting your desk ready…"
              : top
                ? "Here’s what needs you today."
                : "Nothing needs you right now."}
          </h1>
          <p className="page-head__sub">
            {loading
              ? "Reading the book and the pipeline."
              : top
                ? `${awaiting.length} ${awaiting.length === 1 ? "idea is" : "ideas are"} awaiting your decision${
                    p?.day_pnl_pct != null ? `, and the book is ${pct(p.day_pnl_pct)} today` : ""
                  }.`
                : "No idea is waiting on a decision. The desk keeps working; you will be told when something changes."}
          </p>
        </div>
        <div className="page-head__actions">
          <a className="btn btn--secondary btn--sm" href="/dashboard">Full dashboard</a>
          {top ? (
            <a className="btn btn--primary btn--sm" href={`/command-center/${top.analysis_id}`}>
              Review idea
            </a>
          ) : null}
        </div>
      </div>

      {/* ---------- Needs your decision + the book ---------- */}
      <section className="grid g-12" aria-labelledby="decide-h">
        <div className="card card--raised card--accent col-7">
          <div className="card__head">
            <div>
              <p className="label label--accent">Awaiting your decision</p>
              <h2 className="card__title mt-1" id="decide-h">
                {top ? `${top.direction === "buy" ? "Long" : "Short"} ${top.ticker}` : "Nothing staged"}
              </h2>
            </div>
            {awaiting.length > 0 ? (
              <span className="pill pill--warn">{awaiting.length} pending</span>
            ) : (
              <span className="pill pill--neutral">Clear</span>
            )}
          </div>

          {top ? (
            <>
              <div className="stat-head">
                <div className="stat">
                  <p className="label">
                    {top.direction === "buy" ? "Entry" : "Entry"} · {top.timeframe ?? "1d"}
                    {top.position_size_pct != null ? ` · ${top.position_size_pct}% of book` : ""}
                  </p>
                  <p className="stat__value stat__value--hero">
                    {price(top.entry_low ?? top.price_at_signal, top.asset_class)}
                  </p>
                  <div className="stat__delta mt-2">
                    {top.validation?.conviction_score != null ? (
                      <span className="pill pill--gain">
                        Conviction {(top.validation.conviction_score * 10).toFixed(1)} / 10
                      </span>
                    ) : (
                      <span className="pill pill--outline">Quant desk pending</span>
                    )}
                    <span className={`pill pill--${tone(top.direction) || "neutral"}`}>
                      {top.direction === "buy" ? "▲ Long" : "▼ Short"}
                    </span>
                    {/* Numeral, not stars: .pill renders in the mono face and
                        JetBrains Mono has no ★ glyph — it fell back to a box. */}
                    <span className="pill pill--neutral">Rating {top.rating}/5</span>
                  </div>
                </div>
                <dl className="stat-head__aside col gap-3 tr">
                  <div>
                    <dt className="label">Stop</dt>
                    <dd className="num t-lg w-600 mt-1">{price(top.stop_loss, top.asset_class)}</dd>
                  </div>
                  <div>
                    <dt className="label">Target</dt>
                    <dd className="num t-lg w-600 mt-1">{price(top.take_profit, top.asset_class)}</dd>
                  </div>
                </dl>
              </div>

              <div className="card__divider" />

              <p className="t-md muted">
                {top.reasoning
                  ? top.reasoning.slice(0, 240) + (top.reasoning.length > 240 ? "…" : "")
                  : "No thesis was recorded for this idea."}
              </p>
              <p className="t-2xs dim mt-2">
                Derived {relTime(top.created_at)}. Nothing has been sent.
              </p>

              <div className="row gap-2 row--wrap mt-4">
                <a className="btn btn--success btn--sm" href={`/validation/${top.id}`}>
                  Review the evidence
                </a>
                <a className="btn btn--ghost btn--sm" href={`/command-center/${top.analysis_id}`}>
                  See the reasoning
                </a>
              </div>
            </>
          ) : (
            <div className="empty">
              <p className="empty__title">No idea is waiting on you</p>
              <p className="empty__body">
                When an analysis reaches conviction and the quant desk has
                backtested the setup, it appears here for your decision — with
                the exposure it would take, before anything is sent.
              </p>
              <a className="btn btn--secondary btn--sm mt-4" href="/journey">
                Watch the pipeline
              </a>
            </div>
          )}
        </div>

        {/* Book at a glance */}
        <div className="card col-5">
          <div className="card__head">
            <h2 className="card__title">Book at a glance</h2>
            <a className="btn btn--ghost btn--sm" href="/dashboard">Open</a>
          </div>

          {p ? (
            <div className="grid g-2" style={{ gap: "var(--sp-4)" }}>
              <div className="stat">
                <p className="label">Net liquidation</p>
                <p className="stat__value stat__value--sm">{money(p.total_value, { compact: true })}</p>
                {p.day_pnl_pct != null ? (
                  <p className={`num t-2xs ${p.day_pnl_pct >= 0 ? "gain" : "loss"}`}>
                    {p.day_pnl_pct >= 0 ? "▲" : "▼"} {pct(p.day_pnl_pct)}
                  </p>
                ) : null}
              </div>
              <div className="stat">
                <p className="label">Today’s P&amp;L</p>
                <p className={`stat__value stat__value--sm ${p.day_pnl >= 0 ? "gain" : "loss"}`}>
                  {signedMoney(p.day_pnl)}
                </p>
                <p className="num t-2xs dim">realized + unrealized</p>
              </div>
              <div className="stat">
                <p className="label">Runs in flight</p>
                <p className="stat__value stat__value--sm">{data?.active_analyses.length ?? 0}</p>
                <p className="num t-2xs dim">
                  {data?.active_analyses.length ? "streaming now" : "idle"}
                </p>
              </div>
              <div className="stat">
                <p className="label">Sharpe</p>
                <p className="stat__value stat__value--sm">{p.risk.sharpe ?? "—"}</p>
                <p className="num t-2xs dim">
                  {p.risk.sharpe == null ? "collecting snapshots" : "since inception"}
                </p>
              </div>
            </div>
          ) : (
            <div className="empty">
              <p className="empty__title">No book yet</p>
              <p className="empty__body">
                Demo positions and their daily snapshots appear here once the
                first order is filled.
              </p>
            </div>
          )}

          {p?.risk.concentration_warning && p.risk.top_position ? (
            <>
              <div className="card__divider" />
              <p className="t-sm">
                <span className="pill pill--warn">Concentration</span>{" "}
                <span className="muted">
                  {p.risk.top_position.ticker} is {p.risk.top_position.weight_pct}% of the book.
                </span>
              </p>
            </>
          ) : null}
        </div>
      </section>

      {/* ---------- Catalysts + activity ---------- */}
      <section className="grid g-12" aria-labelledby="next-h">
        <div className="card col-6">
          <div className="card__head">
            <h2 className="card__title" id="next-h">Next catalysts</h2>
            <a className="btn btn--ghost btn--sm" href="/calendar">Calendar</a>
          </div>

          {catalysts.length ? (
            <ul className="col list-scroll">
              {catalysts.map((c) => (
                <li
                  key={`${c.ticker}-${c.report_date}`}
                  className="row gap-3 row--between"
                  style={{ padding: "var(--sp-2) 0", borderTop: "1px solid var(--border-subtle)" }}
                >
                  <a href={`/research/${c.ticker}`} className="mono w-600">{c.ticker}</a>
                  <span className="t-xs dim truncate" style={{ flex: 1, minWidth: 0 }}>{c.name}</span>
                  {c.watched ? <span className="pill pill--accent">Watched</span> : null}
                  <span className="mono t-xs nowrap">{shortDate(c.report_date)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="empty">
              <p className="empty__title">
                {earnings && !earnings.available ? "Calendar unavailable" : "No catalysts scheduled"}
              </p>
              <p className="empty__body">
                {earnings && !earnings.available
                  ? "The market-data provider is rate-limited or its key is not configured. It refreshes daily."
                  : "Earnings and economic events for your watchlist will appear here."}
              </p>
            </div>
          )}
        </div>

        <div className="card col-6">
          <div className="card__head">
            <h2 className="card__title">Recent agent activity</h2>
            {data?.active_analyses.length ? <span className="live">Streaming</span> : null}
          </div>

          {data?.active_analyses.length ? (
            <ul className="col list-scroll">
              {data.active_analyses.map((a) => (
                <li
                  key={a.id}
                  className="row gap-3 row--between"
                  style={{ padding: "var(--sp-2) 0", borderTop: "1px solid var(--border-subtle)" }}
                >
                  <a href={`/command-center/${a.id}`} className="mono w-600">{a.ticker}</a>
                  <span className="t-xs dim truncate" style={{ flex: 1, minWidth: 0 }}>
                    {a.current_node ?? a.status}
                  </span>
                  <span className="thinking" aria-label="Working"><span /><span /><span /></span>
                </li>
              ))}
            </ul>
          ) : (data?.ai_conviction ?? []).length ? (
            <ul className="col list-scroll">
              {data!.ai_conviction.slice(0, 6).map((c) => (
                <li
                  key={c.ticker}
                  className="row gap-3 row--between"
                  style={{ padding: "var(--sp-2) 0", borderTop: "1px solid var(--border-subtle)" }}
                >
                  <a href={`/research/${c.ticker}`} className="mono w-600">{c.ticker}</a>
                  <span style={{ color: "var(--accent-text)" }}>{"★".repeat(c.rating)}</span>
                  <span className={`pill pill--${c.action === "sell" ? "loss" : "gain"}`}>
                    {c.action.replace("_", " ").toUpperCase()}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="empty">
              <p className="empty__title">Nothing running</p>
              <p className="empty__body">
                Launch an analysis with <span className="kbd">⌘K</span> — type an
                instrument and a timeframe, like “gold h4”.
              </p>
            </div>
          )}
        </div>
      </section>

      {/* ---------- Divergences (only when the system disagrees with itself) ---------- */}
      {data?.divergences.length ? (
        <section className="card card--inset" aria-label="Divergences">
          <p className="label label--accent mb-2">The system disagrees with itself</p>
          <ul className="col gap-2">
            {data.divergences.map((d) => (
              <li key={d.ticker} className="t-sm">
                <span className="mono w-600">{d.ticker}</span>{" "}
                <span className="muted">{d.message}</span>{" "}
                <a href={`/research/${d.ticker}`}>review →</a>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
