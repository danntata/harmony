"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { authFetch } from "../lib/auth";

/** VT-D Alpha Zoo: browse the 460-factor library, bench a zoo against a
 *  supported universe, ranked IC/IR results with gap-to-leader. */

type Factor = {
  id: string; zoo: string; theme: string[]; universe: string[];
  nickname: string; decay_horizon: number | null;
};

type Bench = {
  id: string; kind: string; zoo: string | null; universe: string; period: string;
  status: string; progress_done: number; progress_total: number;
  results: {
    alive: number; reversed: number; dead: number;
    top5_by_ir: { id: string; ic_mean: number; ir: number; theme: string[];
                  category: string; formula_latex?: string }[];
  } | null;
  error: string | null;
  created_at: string;
};

type UniverseInfo = {
  supported: { id: string; label: string; asset_class: string }[];
  watchlist_benchable: boolean;
  fx_note: string | null;
};

const ZOO_LICENSES: Record<string, string> = {
  academic: "Published academic literature (public domain formulas)",
  alpha101: "WorldQuant “101 Formulaic Alphas” (Kakushadze 2015, arXiv)",
  gtja191: "Guotai Junan Securities 191 alphas (published research)",
  qlib158: "Microsoft Qlib Alpha158 (MIT)",
  fundamental: "Point-in-time fundamental factors (Vibe-Trading, MIT)",
};

export default function AlphaZoo() {
  const [factors, setFactors] = useState<Factor[]>([]);
  const [universes, setUniverses] = useState<UniverseInfo | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [query, setQuery] = useState("");
  const [zoo, setZoo] = useState("academic");
  const [universe, setUniverse] = useState("sp500");
  const [period, setPeriod] = useState("2024-2025");
  const [active, setActive] = useState<Bench | null>(null);
  const [recent, setRecent] = useState<Bench[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadRecent = useCallback(() => {
    authFetch("/v1/alpha/benches").then((r) => r.json())
      .then((d) => setRecent(d.items ?? [])).catch(() => {});
  }, []);

  useEffect(() => {
    authFetch("/v1/alpha/catalog")
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => setFactors(d.alphas ?? []))
      .catch(() => setUnavailable(true));
    authFetch("/v1/alpha/universes").then((r) => r.json()).then(setUniverses).catch(() => {});
    loadRecent();
  }, [loadRecent]);

  // poll the active bench while it runs
  useEffect(() => {
    if (!active || ["completed", "failed"].includes(active.status)) return;
    const t = setInterval(() => {
      authFetch(`/v1/alpha/bench/${active.id}`).then((r) => r.json())
        .then((b) => { setActive(b); if (["completed", "failed"].includes(b.status)) loadRecent(); });
    }, 5000);
    return () => clearInterval(t);
  }, [active, loadRecent]);

  const zoos = useMemo(() => {
    const counts: Record<string, number> = {};
    factors.forEach((f) => { counts[f.zoo] = (counts[f.zoo] ?? 0) + 1; });
    return counts;
  }, [factors]);

  const filtered = useMemo(() => {
    const q = query.toLowerCase();
    return factors.filter((f) =>
      f.zoo === zoo &&
      (!q || f.id.toLowerCase().includes(q) || f.nickname?.toLowerCase().includes(q) ||
        f.theme?.some((t) => t.includes(q))),
    ).slice(0, 40);
  }, [factors, zoo, query]);

  async function runBench() {
    setBusy(true); setError(null);
    const res = await authFetch("/v1/alpha/bench", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: "bench", zoo, universe, period }),
    });
    const body = await res.json();
    setBusy(false);
    if (!res.ok) {
      setError(typeof body.detail === "string" ? body.detail : "bench refused");
      return;
    }
    setActive({ id: body.id, kind: "bench", zoo, universe, period,
                status: "queued", progress_done: 0, progress_total: 0,
                results: null, error: null, created_at: new Date().toISOString() });
  }

  if (unavailable) {
    return (
      <section className="glass flex flex-col gap-2 p-5">
        <h2 className="font-display text-lg font-semibold">Alpha Zoo</h2>
        <p className="text-sm" style={{ color: "var(--ink-3)" }}>
          The factor engine is unreachable right now — the library will appear
          when it recovers.
        </p>
      </section>
    );
  }

  const results = active?.results;
  const leader = results?.top5_by_ir?.[0]?.ir ?? null;

  return (
    <section className="glass flex flex-col gap-4 p-5">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-display text-lg font-semibold">Alpha Zoo</h2>
        <span className="text-xs" style={{ color: "var(--ink-3)" }}>
          {factors.length} pre-built quant factors · IC/IR benched on demand
        </span>
      </div>

      {/* zoo tabs + search */}
      <div className="flex flex-wrap items-center gap-2">
        {Object.entries(zoos).map(([z, n]) => (
          <button key={z} type="button" onClick={() => setZoo(z)}
            className="rounded-lg px-3 py-1 text-xs"
            style={zoo === z
              ? { background: "var(--steel)", color: "var(--ground)", fontWeight: 600 }
              : { color: "var(--ink-2)" }}>
            {z} <span style={{ opacity: 0.7 }}>({n})</span>
          </button>
        ))}
        <input
          value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder="search factor / theme…"
          className="glass ml-auto px-3 py-1 text-xs outline-none"
        />
      </div>
      <p className="text-[10px]" style={{ color: "var(--ink-3)" }}>
        {ZOO_LICENSES[zoo] ?? ""}
      </p>

      {/* factor list */}
      <div className="max-h-56 overflow-y-auto">
        <table className="w-full text-xs">
          <tbody className="font-mono">
            {filtered.map((f) => (
              <tr key={f.id} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="py-1 pr-3">{f.id}</td>
                <td className="py-1 pr-3" style={{ color: "var(--ink-2)" }}>{f.nickname}</td>
                <td className="py-1 pr-3" style={{ color: "var(--ink-3)" }}>{f.theme?.join(" · ")}</td>
                <td className="py-1" style={{ color: "var(--ink-3)" }}>{f.universe?.join(" ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* bench launcher */}
      <div className="flex flex-wrap items-center gap-2 border-t pt-3" style={{ borderColor: "var(--border)" }}>
        <span className="text-xs" style={{ color: "var(--ink-2)" }}>Bench <b>{zoo}</b> on</span>
        <select value={universe} onChange={(e) => setUniverse(e.target.value)}
                className="glass px-2 py-1 text-xs outline-none">
          {(universes?.supported ?? []).map((u) => (
            <option key={u.id} value={u.id}>{u.label}</option>
          ))}
        </select>
        <input value={period} onChange={(e) => setPeriod(e.target.value)}
               className="glass w-28 px-2 py-1 text-xs outline-none" placeholder="YYYY-YYYY" />
        <button type="button" onClick={runBench} disabled={busy}
          className="rounded-xl px-4 py-1 text-xs font-semibold disabled:opacity-50"
          style={{ background: "var(--steel)", color: "var(--ground)" }}>
          Run bench
        </button>
        {error && <span className="text-xs" style={{ color: "var(--loss)" }}>{error}</span>}
      </div>
      {universes && !universes.watchlist_benchable && universes.fx_note && (
        <p className="text-[10px]" style={{ color: "var(--ink-3)" }}>{universes.fx_note}</p>
      )}

      {/* active bench progress + results */}
      {active && (
        <div className="flex flex-col gap-2 rounded-xl p-3"
             style={{ background: "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
          <div className="flex items-center gap-3 text-xs">
            <b>{active.zoo}</b> on {active.universe} · {active.period}
            <span style={{ color: active.status === "failed" ? "var(--loss)" : "var(--steel)" }}>
              {active.status}
              {active.status === "running" && active.progress_total > 0 &&
                ` ${active.progress_done}/${active.progress_total}`}
            </span>
          </div>
          {active.status === "running" && active.progress_total > 0 && (
            <div className="h-1.5 w-full rounded" style={{ background: "var(--border)" }}>
              <div className="h-1.5 rounded" style={{
                width: `${(active.progress_done / active.progress_total) * 100}%`,
                background: "var(--steel)",
              }} />
            </div>
          )}
          {active.status === "failed" && (
            <p className="text-xs" style={{ color: "var(--loss)" }}>{active.error}</p>
          )}
          {results && (
            <>
              <div className="flex gap-4 text-xs font-mono">
                <span style={{ color: "var(--gain)" }}>alive {results.alive}</span>
                <span style={{ color: "var(--gold)" }}>reversed {results.reversed}</span>
                <span style={{ color: "var(--ink-3)" }}>dead {results.dead}</span>
              </div>
              <table className="w-full text-xs">
                <thead>
                  <tr style={{ color: "var(--ink-3)" }}>
                    {["factor", "IC mean", "IR", "gap to leader", "themes", "category"].map((h) => (
                      <th key={h} className="pb-1 pr-4 text-left font-normal uppercase tracking-wider text-[9px]">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="font-mono">
                  {results.top5_by_ir.map((r) => (
                    <tr key={r.id} style={{ borderTop: "1px solid var(--border)" }}>
                      <td className="py-1 pr-4">{r.id}</td>
                      <td className="py-1 pr-4">{r.ic_mean.toFixed(4)}</td>
                      <td className="py-1 pr-4">{r.ir.toFixed(4)}</td>
                      <td className="py-1 pr-4" style={{ color: "var(--ink-3)" }}>
                        {leader != null ? (leader - r.ir).toFixed(4) : "—"}
                      </td>
                      <td className="py-1 pr-4" style={{ color: "var(--ink-3)" }}>{r.theme?.join(" · ")}</td>
                      <td className="py-1" style={{
                        color: r.category === "alive" ? "var(--gain)"
                          : r.category === "reversed" ? "var(--gold)" : "var(--ink-3)",
                      }}>{r.category}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}

      {/* recent benches */}
      {recent.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {recent.slice(0, 6).map((b) => (
            <button key={b.id} type="button" onClick={() => setActive(b)}
              className="rounded-lg px-2.5 py-1 text-[10px]"
              style={{
                background: "color-mix(in srgb, var(--steel) 8%, transparent)",
                color: b.status === "failed" ? "var(--loss)" : "var(--ink-2)",
              }}>
              {b.zoo ?? "compare"} · {b.universe} · {b.status}
            </button>
          ))}
        </div>
      )}
      <p className="text-[10px]" style={{ color: "var(--ink-3)" }}>
        IC/IR measure historical rank-correlation with forward returns — not a
        guarantee of future performance. Benches count against your workspace
        compute quota.
      </p>
    </section>
  );
}
