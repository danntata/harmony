"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AssetBadge from "../../../components/AssetBadge";
import Disclaimer from "../../../components/Disclaimer";
import SessionClock from "../../../components/SessionClock";
import { AssetClass, hasPips } from "../../../lib/instruments";
import PriceChart from "../../../components/PriceChart";
import { API, authFetch, getToken } from "../../../lib/auth";

type Decision = {
  rating?: number;
  action?: string;
  confidence?: number;
  thesis_summary?: string;
  key_risks?: string[];
  horizon?: string;
  raw?: string;
};

type ReportFull = {
  analysis_id: string;
  asset_class?: AssetClass;
  trade_date: string;
  created_at: string;
  decision: Decision;
  sections: {
    fundamentals?: string;
    technical?: string;
    news?: string;
    sentiment?: string;
    debate?: { round: number; of: number; bull_summary: string; bear_summary: string }[];
    risk?: Record<string, string>;
  };
};

type HistoryRow = { analysis_id: string; trade_date: string; created_at: string; decision: Decision };

const ACTION_LABEL: Record<string, string> = {
  strong_buy: "STRONG BUY", buy: "BUY", hold: "HOLD",
  sell: "SELL", strong_sell: "STRONG SELL",
};

const SECTION_TITLES: [keyof ReportFull["sections"], string][] = [
  ["fundamentals", "Fundamental Analysis"],
  ["technical", "Technical Analysis"],
  ["news", "News Analysis"],
  ["sentiment", "Sentiment Analysis"],
];

function Stars({ rating }: { rating?: number }) {
  if (!rating) return null;
  return (
    <span className="text-lg" style={{ color: "var(--gold)" }}>
      {"★".repeat(rating)}
      <span style={{ color: "var(--border)" }}>{"★".repeat(5 - rating)}</span>
    </span>
  );
}

export default function ResearchPage() {
  const { ticker: raw } = useParams<{ ticker: string }>();
  const ticker = decodeURIComponent(raw ?? "").toUpperCase();
  const router = useRouter();
  const [latest, setLatest] = useState<ReportFull | null>(null);
  const [history, setHistory] = useState<HistoryRow[]>([]);
  const [watched, setWatched] = useState(false);
  const [timeframe, setTimeframe] = useState("1d");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const res = await authFetch(`/v1/research/${ticker}`);
    const body = await res.json();
    setLatest(body.latest);
    setHistory(body.history ?? []);
    setLoaded(true);
    const wl = await (await authFetch(`/v1/watchlist`)).json();
    setWatched(
      (wl.items ?? []).some((i: { ticker: string }) => i.ticker === ticker),
    );
  }, [ticker]);

  useEffect(() => {
    if (!getToken()) {
      router.push("/login");
      return;
    }
    load().catch(() => setLoaded(true));
  }, [load, router]);

  async function runAnalysis() {
    setBusy(true);
    try {
      const res = await authFetch(`/v1/analyses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, timeframe }),
      });
      if (res.ok) {
        const { id } = await res.json();
        router.push(`/command-center/${id}`);
      } else setBusy(false);
    } catch {
      setBusy(false);
    }
  }

  async function toggleWatch() {
    setWatched(!watched);
    await authFetch(`/v1/watchlist/${ticker}`, {
      method: watched ? "DELETE" : "PUT",
    }).catch(() => setWatched(watched));
  }

  const decision = latest?.decision ?? {};

  return (
    <div className="flex flex-col gap-5">
      <div className="glass flex flex-wrap items-center gap-4 px-5 py-3">
        <h1 className="font-display text-2xl font-semibold">{ticker}</h1>
        <AssetBadge assetClass={latest?.asset_class} />
        <button
          type="button"
          onClick={toggleWatch}
          className="text-sm underline"
          style={{ color: watched ? "var(--gold)" : "var(--steel)" }}
        >
          {watched ? "★ Watching" : "☆ Add to watchlist"}
        </button>
        <span className="ml-auto flex gap-3">
          {latest && (
            <a
              href={`${API}/v1/research/${ticker}/report.pdf?access_token=${encodeURIComponent(getToken() ?? "")}`}
              className="text-sm underline"
              style={{ color: "var(--steel)" }}
            >
              Export PDF
            </a>
          )}
          <button
            type="button"
            onClick={runAnalysis}
            disabled={busy}
            className="rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50"
            style={{ background: "var(--steel)", color: "var(--ground)" }}
          >
            {busy ? "Starting…" : `Run ${timeframe.toUpperCase()} analysis`}
          </button>
        </span>
      </div>

      {hasPips(latest?.asset_class) && <SessionClock />}

      <div className="glass p-4">
        <div className="mb-2 flex gap-1">
          {["15m", "1h", "4h", "1d"].map((tf) => (
            <button
              key={tf}
              type="button"
              onClick={() => setTimeframe(tf)}
              className="rounded-lg px-2.5 py-1 font-mono text-xs"
              style={
                timeframe === tf
                  ? { background: "var(--steel)", color: "var(--ground)", fontWeight: 700 }
                  : { color: "var(--ink-3)" }
              }
            >
              {tf.toUpperCase()}
            </button>
          ))}
        </div>
        <PriceChart ticker={ticker} assetClass={latest?.asset_class} interval={timeframe} />
      </div>

      {!loaded ? (
        <div className="glass p-8 text-sm" style={{ color: "var(--ink-3)" }}>
          Loading research…
        </div>
      ) : !latest ? (
        <div className="glass p-8">
          <p className="font-display text-xl mb-2">No research yet</p>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>
            Run an analysis and the five agent teams will produce the first
            investment memo for {ticker}.
          </p>
        </div>
      ) : (
        <>
          <div className="glass border-l-4 p-5" style={{ borderLeftColor: "var(--gold)" }}>
            <div className="flex flex-wrap items-baseline gap-4">
              <span className="font-display text-2xl font-semibold">
                {ACTION_LABEL[decision.action ?? ""] ?? decision.action ?? "—"}
              </span>
              <Stars rating={decision.rating} />
              {decision.confidence != null && (
                <span className="font-mono text-sm" style={{ color: "var(--ink-2)" }}>
                  {Math.round(decision.confidence * 100)}% confidence
                  {decision.horizon ? ` · ${decision.horizon}` : ""}
                </span>
              )}
              <span className="ml-auto text-xs" style={{ color: "var(--ink-3)" }}>
                analyzed {new Date(latest.created_at).toLocaleString()}
              </span>
            </div>
            {(decision.thesis_summary ?? decision.raw) && (
              <p className="mt-2 text-sm" style={{ color: "var(--ink-2)" }}>
                {decision.thesis_summary ?? decision.raw}
              </p>
            )}
            {decision.key_risks && decision.key_risks.length > 0 && (
              <p className="mt-1 text-xs" style={{ color: "var(--ink-3)" }}>
                Key risks: {decision.key_risks.join(" · ")}
              </p>
            )}
          </div>

          {SECTION_TITLES.map(([key, title]) => {
            const body = latest.sections[key];
            if (!body || typeof body !== "string") return null;
            return (
              <section key={key} className="glass p-5">
                <h2 className="font-display text-lg font-semibold mb-2">{title}</h2>
                <p className="text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
                  {body}
                </p>
              </section>
            );
          })}

          {latest.sections.debate && latest.sections.debate.length > 0 && (
            <section className="glass p-5">
              <h2 className="font-display text-lg font-semibold mb-3">
                Bull vs Bear Debate
              </h2>
              {latest.sections.debate.map((rnd) => (
                <div
                  key={rnd.round}
                  className="mb-3 border-l-2 pl-3"
                  style={{ borderColor: "var(--gold)" }}
                >
                  <p className="text-[10px] font-bold uppercase tracking-wider" style={{ color: "var(--gold)" }}>
                    Round {rnd.round} of {rnd.of}
                  </p>
                  <p className="text-sm" style={{ color: "var(--gain)" }}>🐂 {rnd.bull_summary}</p>
                  <p className="text-sm" style={{ color: "var(--loss)" }}>🐻 {rnd.bear_summary}</p>
                </div>
              ))}
            </section>
          )}

          {latest.sections.risk && (
            <section className="glass p-5">
              <h2 className="font-display text-lg font-semibold mb-2">Risk Assessment</h2>
              <p className="text-sm" style={{ color: "var(--ink-2)" }}>
                {Object.entries(latest.sections.risk)
                  .filter(([, v]) => v)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(" · ")}
              </p>
            </section>
          )}
        </>
      )}

      {history.length > 1 && (
        <section>
          <h2 className="text-xs font-semibold uppercase tracking-widest mb-2" style={{ color: "var(--ink-3)" }}>
            Analysis history
          </h2>
          <ul className="flex flex-col gap-2">
            {history.map((h) => (
              <li key={h.analysis_id}>
                <a
                  href={`/command-center/${h.analysis_id}`}
                  className="glass flex items-center gap-4 px-4 py-2 text-sm hover:opacity-80"
                >
                  <span style={{ color: "var(--ink-3)" }}>{h.trade_date}</span>
                  <Stars rating={h.decision?.rating} />
                  <span className="ml-auto text-xs uppercase font-semibold" style={{ color: "var(--ink-2)" }}>
                    {ACTION_LABEL[h.decision?.action ?? ""] ?? h.decision?.action ?? ""}
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Disclaimer leverage={hasPips(latest?.asset_class)} />
    </div>
  );
}
