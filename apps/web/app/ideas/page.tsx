"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import AssetBadge from "../../components/AssetBadge";
import FilterBar from "../../components/FilterBar";
import ConvictionDial from "../../components/ConvictionDial";
import Disclaimer from "../../components/Disclaimer";
import { AssetClass, formatPrice, hasPips, pipDistance } from "../../lib/instruments";
import { authFetch, getToken } from "../../lib/auth";

type Idea = {
  id: string;
  analysis_id: string;
  ticker: string;
  asset_class?: AssetClass;
  direction: "buy" | "sell" | "watch";
  rating: number;
  confidence: number | null;
  entry_low: number | null;
  entry_high: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  position_size_pct: number | null;
  price_at_signal: number | null;
  reasoning: string;
  risk_factors: string[];
  horizon: string | null;
  status: string;
  outcome: string | null;
  realized_move_pct: number | null;
  close_price: number | null;
  expires_at: string | null;
  created_at: string;
  operator_status: string | null;
  validation: {
    status: "pending" | "validated" | "failed" | "unavailable";
    conviction_score: number | null;
    win_rate: number | null;
    mc_confidence: number | null;
    cache_hit: boolean;
    validated_against_at: string | null;
  } | null;
};

const VAL_BADGE: Record<string, { label: string; color: string }> = {
  pending: { label: "validating…", color: "var(--steel)" },
  validated: { label: "backtested", color: "var(--gain)" },
  unavailable: { label: "quant n/a", color: "var(--ink-3)" },
  failed: { label: "quant n/a", color: "var(--ink-3)" },
};

function QuantChip({ idea }: { idea: Idea }) {
  const v = idea.validation;
  if (!v) return null;
  const badge = VAL_BADGE[v.status] ?? VAL_BADGE.unavailable;
  return (
    <a
      href={`/validation/${idea.id}`}
      className="flex items-center gap-3 rounded-xl px-3 py-1.5 hover:opacity-80"
      style={{ background: "color-mix(in srgb, var(--steel) 8%, transparent)" }}
      title="Quant desk validation — backtest of this exact setup"
    >
      <span className="flex flex-col items-end">
        <span className="text-[10px] font-bold tracking-wider" style={{ color: badge.color }}>
          {badge.label}
        </span>
        {v.status === "validated" && v.win_rate != null && (
          <span className="font-mono text-[10px]" style={{ color: "var(--ink-2)" }}>
            {(v.win_rate * 100).toFixed(0)}% win rate
          </span>
        )}
        {v.cache_hit && v.validated_against_at && (
          <span className="text-[9px]" style={{ color: "var(--ink-3)" }}>
            vs run {new Date(v.validated_against_at).toLocaleDateString()}
          </span>
        )}
      </span>
      <ConvictionDial score={v.conviction_score} size={44} />
    </a>
  );
}

const DIR_STYLE: Record<string, { label: string; color: string }> = {
  buy: { label: "BUY", color: "var(--gain)" },
  sell: { label: "SELL", color: "var(--loss)" },
  watch: { label: "WATCH", color: "var(--steel)" },
};

function Rails({ idea }: { idea: Idea }) {
  const points = [idea.stop_loss, idea.entry_low, idea.entry_high, idea.take_profit, idea.price_at_signal]
    .filter((v): v is number => v != null);
  if (points.length < 3) return null;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min || 1;
  const x = (v: number) => 4 + ((v - min) / span) * 92; // % with padding

  return (
    <div className="relative mt-1 h-10 w-full" aria-hidden>
      <div className="absolute inset-x-0 top-3.5 h-1 rounded" style={{ background: "var(--border)" }} />
      {idea.entry_low != null && idea.entry_high != null && (
        <div
          className="absolute top-3.5 h-1 rounded"
          style={{
            left: `${x(idea.entry_low)}%`,
            width: `${Math.max(1, x(idea.entry_high) - x(idea.entry_low))}%`,
            background: "color-mix(in srgb, var(--gain) 45%, transparent)",
          }}
        />
      )}
      {([
        [idea.stop_loss, "stop", "var(--loss)"],
        [idea.take_profit, "target", "var(--gold)"],
        [idea.price_at_signal, "signal", "var(--ink-3)"],
      ] as [number | null, string, string][]).map(([v, label, color]) =>
        v != null ? (
          <span key={label}>
            <span
              className="absolute top-2 h-4 w-0.5 rounded"
              style={{ left: `${x(v)}%`, background: color }}
            />
            <span
              className="absolute top-6 -translate-x-1/2 font-mono text-[9px] whitespace-nowrap"
              style={{ left: `${x(v)}%`, color: "var(--ink-3)" }}
            >
              {label} {formatPrice(idea.asset_class, idea.ticker, v)}
            </span>
          </span>
        ) : null,
      )}
    </div>
  );
}

type Confirmation = {
  instrument: string; direction: string; units: number;
  reference_price: number; stop_loss: number; take_profit: number | null;
  risk_pct: number; risk_usd: number; account_balance: number; broker: string;
  capacity: { trades_today: number; max_trades_per_day: number | null };
};

function ExecuteFlow({ idea, enabled }: { idea: Idea; enabled: boolean }) {
  const [sheet, setSheet] = useState<{ token: string; conf: Confirmation } | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!enabled || idea.status !== "active" || idea.direction === "watch") return null;

  const errText = (detail: unknown, fallback: string) =>
    typeof detail === "string" ? detail : fallback;

  async function tapOne() {
    setBusy(true); setError(null);
    const res = await authFetch(`/v1/ideas/${idea.id}/execute`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ risk_pct: 1.0 }),
    });
    const body = await res.json();
    setBusy(false);
    if (!res.ok) { setError(errText(body.detail, "cannot execute")); return; }
    setSheet({ token: body.intent_token, conf: body.confirmation });
  }

  async function tapTwo() {
    if (!sheet) return;
    setBusy(true); setError(null);
    const res = await authFetch("/v1/execution/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ intent_token: sheet.token }),
    });
    const body = await res.json();
    setBusy(false); setSheet(null);
    if (!res.ok) { setError(errText(body.detail, "order failed")); return; }
    setResult(body.status === "filled"
      ? `Demo ${idea.direction} filled @ ${body.fill_price}`
      : `Rejected: ${body.reject_reason}`);
  }

  return (
    <>
      <div className="flex items-center gap-3">
        <button
          type="button" onClick={tapOne} disabled={busy}
          className="rounded-lg px-3 py-1 text-xs font-semibold disabled:opacity-50"
          style={{ background: "color-mix(in srgb, var(--steel) 22%, transparent)", color: "var(--ink-1)" }}
        >
          Execute on demo
        </button>
        {result && <span className="text-xs" style={{ color: "var(--gain)" }}>{result}</span>}
        {error && <span className="text-xs" style={{ color: "var(--loss)" }}>{error}</span>}
      </div>

      {sheet && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4"
             style={{ background: "rgba(0,0,0,0.55)" }}>
          <div className="glass flex w-full max-w-md flex-col gap-3 p-6">
            <h2 className="font-display text-lg">Confirm demo order</h2>
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-sm">
              <span style={{ color: "var(--ink-3)" }}>Instrument</span><span>{sheet.conf.instrument}</span>
              <span style={{ color: "var(--ink-3)" }}>Direction</span>
              <span style={{ color: sheet.conf.direction === "buy" ? "var(--gain)" : "var(--loss)" }}>
                {sheet.conf.direction.toUpperCase()}
              </span>
              <span style={{ color: "var(--ink-3)" }}>Units</span><span>{sheet.conf.units.toLocaleString()}</span>
              <span style={{ color: "var(--ink-3)" }}>Reference</span>
              <span>{formatPrice(idea.asset_class, idea.ticker, sheet.conf.reference_price)}</span>
              <span style={{ color: "var(--ink-3)" }}>Stop loss</span>
              <span>
                {formatPrice(idea.asset_class, idea.ticker, sheet.conf.stop_loss)}
                {hasPips(idea.asset_class) &&
                  ` (${pipDistance(idea.asset_class!, idea.ticker, sheet.conf.reference_price, sheet.conf.stop_loss)} pips)`}
              </span>
              <span style={{ color: "var(--ink-3)" }}>Take profit</span>
              <span>{sheet.conf.take_profit != null ? formatPrice(idea.asset_class, idea.ticker, sheet.conf.take_profit) : "—"}</span>
              <span style={{ color: "var(--ink-3)" }}>Risk</span>
              <span>{sheet.conf.risk_pct}% · ${sheet.conf.risk_usd.toLocaleString()}</span>
              <span style={{ color: "var(--ink-3)" }}>Mandate today</span>
              <span>{sheet.conf.capacity.trades_today}/{sheet.conf.capacity.max_trades_per_day ?? "—"} trades</span>
            </div>
            <p className="text-xs" style={{ color: "var(--ink-3)" }}>
              Demo account ({sheet.conf.broker}) — no real money moves. Expires in 2 minutes.
            </p>
            <div className="flex gap-2">
              <button type="button" onClick={tapTwo} disabled={busy}
                className="rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50"
                style={{ background: "var(--steel)", color: "var(--ground)" }}>
                Confirm order
              </button>
              <button type="button" onClick={() => setSheet(null)}
                className="rounded-xl px-4 py-1.5 text-sm" style={{ color: "var(--ink-2)" }}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function IdeaCard({ idea, execEnabled }: { idea: Idea; execEnabled: boolean }) {
  const [open, setOpen] = useState(false);
  const dir = DIR_STYLE[idea.direction] ?? DIR_STYLE.watch;
  return (
    <article className="glass flex flex-col gap-2 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <a href={`/research/${idea.ticker}`} className="font-mono text-base font-bold hover:underline">
          {idea.ticker}
        </a>
        <span
          className="rounded-full px-2 py-0.5 text-[10px] font-bold tracking-wider"
          style={{ color: dir.color, background: `color-mix(in srgb, ${dir.color} 14%, transparent)` }}
        >
          {dir.label}
        </span>
        <AssetBadge assetClass={idea.asset_class} />
        <span style={{ color: "var(--gold)" }}>
          {"★".repeat(idea.rating)}
          <span style={{ color: "var(--border)" }}>{"★".repeat(5 - idea.rating)}</span>
        </span>
        {idea.confidence != null && (
          <span className="font-mono text-xs" style={{ color: "var(--ink-2)" }}>
            {Math.round(idea.confidence * 100)}%
          </span>
        )}
        {idea.horizon && (
          <span className="text-xs" style={{ color: "var(--ink-3)" }}>{idea.horizon}</span>
        )}
        <span className="ml-auto text-xs" style={{ color: "var(--ink-3)" }}>
          {idea.status === "active"
            ? `expires ${idea.expires_at ? new Date(idea.expires_at).toLocaleDateString() : "—"}`
            : `${idea.status}${idea.outcome ? ` · ${idea.outcome}` : ""}${
                idea.realized_move_pct != null ? ` · ${idea.realized_move_pct > 0 ? "+" : ""}${idea.realized_move_pct}%` : ""
              }`}
        </span>
        <QuantChip idea={idea} />
        {idea.operator_status && (
          <span
            className="rounded-full px-2 py-0.5 text-[9px] font-bold tracking-wider"
            title="Operator judgment set from the Fincept command deck"
            style={idea.operator_status === "approve"
              ? { color: "var(--gain)", background: "color-mix(in srgb, var(--gain) 13%, transparent)" }
              : idea.operator_status === "reject"
                ? { color: "var(--loss)", background: "color-mix(in srgb, var(--loss) 13%, transparent)" }
                : { color: "var(--gold)", background: "color-mix(in srgb, var(--gold) 13%, transparent)" }}
          >
            OPERATOR: {idea.operator_status.toUpperCase().replace("_", " ")}
          </span>
        )}
      </div>

      {idea.status === "active" && <Rails idea={idea} />}

      <div className="flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs" style={{ color: "var(--ink-2)" }}>
        {idea.position_size_pct != null && <span>size {idea.position_size_pct}%</span>}
        {idea.price_at_signal != null && (
          <span>signal @ {formatPrice(idea.asset_class, idea.ticker, idea.price_at_signal)}</span>
        )}
        {hasPips(idea.asset_class) && idea.price_at_signal != null && idea.stop_loss != null && (
          <span>
            stop {pipDistance(idea.asset_class!, idea.ticker, idea.price_at_signal, idea.stop_loss)} pips
            {idea.take_profit != null &&
              ` · target ${pipDistance(idea.asset_class!, idea.ticker, idea.price_at_signal, idea.take_profit)} pips`}
          </span>
        )}
        {idea.close_price != null && (
          <span>closed @ {formatPrice(idea.asset_class, idea.ticker, idea.close_price)}</span>
        )}
      </div>

      <ExecuteFlow idea={idea} enabled={execEnabled} />

      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="self-start text-xs underline"
        style={{ color: "var(--steel)" }}
      >
        {open ? "hide reasoning" : "reasoning & evidence"}
      </button>
      {open && (
        <div className="text-sm" style={{ color: "var(--ink-2)" }}>
          <p>{idea.reasoning}</p>
          {idea.risk_factors.length > 0 && (
            <p className="mt-1 text-xs" style={{ color: "var(--ink-3)" }}>
              Risks: {idea.risk_factors.join(" · ")}
            </p>
          )}
          <p className="mt-1 text-xs">
            <a href={`/research/${idea.ticker}`} className="underline" style={{ color: "var(--steel)" }}>
              Full memo →
            </a>{" "}
            <a href={`/command-center/${idea.analysis_id}`} className="underline" style={{ color: "var(--steel)" }}>
              Source analysis →
            </a>
          </p>
        </div>
      )}
    </article>
  );
}

export default function IdeasPage() {
  const router = useRouter();
  const [view, setView] = useState<"active" | "closed" | "all">("active");
  const [items, setItems] = useState<Idea[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [execEnabled, setExecEnabled] = useState(false);
  // filter state lives in the URL; FilterBar hands us the query string
  const filterQS = useRef<string>("");

  useEffect(() => {
    authFetch("/v1/execution/status")
      .then((r) => r.json())
      .then((s) => setExecEnabled(Boolean(s.enabled && !s.halted)))
      .catch(() => {});
  }, []);

  const load = useCallback(() => {
    const qs = filterQS.current ? `&${filterQS.current}` : "";
    authFetch(`/v1/ideas?status=${view}&limit=200${qs}`)
      .then((r) => r.json())
      .then((d) => { setItems(d.items ?? []); setLoaded(true); })
      .catch(() => setLoaded(true));
  }, [view]);

  const onFilterChange = useCallback((qs: string) => {
    filterQS.current = qs;
    setLoaded(false);
    load();
  }, [load]);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  return (
    <div className="flex flex-col gap-4">
      <div className="glass flex items-center gap-3 px-5 py-3">
        <h1 className="font-display text-2xl">Trade ideas</h1>
        <span className="ml-auto flex gap-1">
          {(["active", "closed", "all"] as const).map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => setView(v)}
              className="rounded-lg px-3 py-1 text-sm"
              style={
                view === v
                  ? { background: "var(--steel)", color: "var(--ground)", fontWeight: 600 }
                  : { color: "var(--ink-2)" }
              }
            >
              {v}
            </button>
          ))}
        </span>
      </div>

      <FilterBar onChange={onFilterChange} />

      {!loaded ? (
        <div className="glass p-8 text-sm" style={{ color: "var(--ink-3)" }}>Loading…</div>
      ) : items.length === 0 ? (
        <div className="glass p-8">
          <p className="font-display text-xl mb-2">
            {view === "active" ? "No active ideas" : "No closed ideas yet"}
          </p>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>
            Conviction verdicts (4–5★ buys, 1–2★ sells) automatically become
            trade ideas with entry, stop, and target levels.
          </p>
        </div>
      ) : (
        items.map((idea) => <IdeaCard key={idea.id} idea={idea} execEnabled={execEnabled} />)
      )}
      <Disclaimer leverage={items.some((i) => hasPips(i.asset_class))} />
    </div>
  );
}
