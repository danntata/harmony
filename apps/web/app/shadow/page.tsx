"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Disclaimer from "../../components/Disclaimer";
import { API, authFetch, getToken } from "../../lib/auth";

/** VT-D Shadow Account: "what your discipline cost you" — framed as
 *  diagnostic and improvable, never judgment. No metric here rewards
 *  trade frequency or size (wellbeing guardrail, copy-reviewed). */

type Diagnostic = { detected: boolean | null; note: string } & Record<string, unknown>;

type Journal = {
  id: string; filename: string; row_count: number; created_at: string;
  warnings?: string[];
  profile?: {
    trades: number; closed: number; win_rate: number | null;
    avg_holding_days: number | null; pnl_total: number | null;
    pnl_ratio: number | null; max_drawdown: number | null;
    diagnostics: Record<string, Diagnostic>;
  };
  adherence?: {
    agreed: { trades: number; realized_pnl: number; win_rate: number | null };
    overrode: { trades: number; realized_pnl: number; win_rate: number | null };
    off_book: { trades: number; realized_pnl: number; win_rate: number | null };
    signals_not_acted_on: number;
    note: string;
  };
};

const DIAG_COPY: Record<string, { label: string; improve: string }> = {
  disposition_effect: {
    label: "Holding losers, cutting winners",
    improve: "A pre-committed exit rule (like the stop on every Harmony signal) removes the in-the-moment decision entirely.",
  },
  overtrading: {
    label: "Re-entering quickly after losses",
    improve: "A cooling-off window after a stop-out is the single highest-leverage habit change in most journals.",
  },
  momentum_chasing: {
    label: "Late entries",
    improve: "Entering on a planned level (entry zone) instead of on movement removes the chase.",
  },
  anchoring: {
    label: "Round-number fixation",
    improve: "Structure-based levels (like signal stops/targets) beat psychologically round ones.",
  },
};

function Pnl({ v }: { v: number | null | undefined }) {
  if (v == null) return <span style={{ color: "var(--ink-3)" }}>—</span>;
  return (
    <span style={{ color: v >= 0 ? "var(--gain)" : "var(--loss)" }}>
      {v >= 0 ? "+" : "−"}${Math.abs(v).toLocaleString(undefined, { maximumFractionDigits: 2 })}
    </span>
  );
}

export default function ShadowPage() {
  const router = useRouter();
  const [journals, setJournals] = useState<{ id: string; filename: string; row_count: number; created_at: string }[]>([]);
  const [report, setReport] = useState<Journal | null>(null);
  const [csvText, setCsvText] = useState<string | null>(null);
  const [filename, setFilename] = useState("journal.csv");
  const [preview, setPreview] = useState<{ detected_mapping: Record<string, string>; rows_parsed: number; warnings: string[] } | null>(null);
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    authFetch("/v1/shadow/journals").then((r) => r.json())
      .then((d) => setJournals(d.items ?? [])).catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    setError(null); setPreview(null); setReport(null);
    if (f.size > 2 * 1024 * 1024) { setError("file too large (2 MB max)"); return; }
    const text = await f.text();
    setCsvText(text); setFilename(f.name);
    const res = await authFetch("/v1/shadow/journals/preview", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv_text: text }),
    });
    const body = await res.json();
    if (!res.ok) { setError(typeof body.detail === "string" ? body.detail : "cannot read file"); return; }
    setPreview(body);
  }

  async function analyze() {
    if (!csvText) return;
    setBusy(true); setError(null);
    const res = await authFetch("/v1/shadow/journals", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv_text: csvText, filename, consent }),
    });
    const body = await res.json();
    setBusy(false);
    if (!res.ok) { setError(typeof body.detail === "string" ? body.detail : "analysis failed"); return; }
    setReport(body); setPreview(null); setCsvText(null); setConsent(false);
    load();
  }

  async function open(id: string) {
    const res = await authFetch(`/v1/shadow/journals/${id}`);
    if (res.ok) setReport(await res.json());
  }

  async function remove(id: string) {
    await authFetch(`/v1/shadow/journals/${id}`, { method: "DELETE" });
    if (report?.id === id) setReport(null);
    load();
  }

  const p = report?.profile;
  const a = report?.adherence;

  return (
    <div className="flex flex-col gap-4">
      <div className="glass px-5 py-3">
        <h1 className="font-display text-2xl">Shadow Account</h1>
        <p className="text-xs" style={{ color: "var(--ink-3)" }}>
          Upload a broker journal to see your own trading patterns clearly —
          and how your decisions compared with the research desk. Diagnostic,
          improvable, and private to you.
        </p>
      </div>

      {/* upload + consent */}
      <section className="glass flex flex-col gap-3 p-5">
        <input type="file" accept=".csv,text/csv" onChange={onFile} className="text-xs" aria-label="Journal CSV" />
        {preview && (
          <>
            <div className="text-xs" style={{ color: "var(--ink-2)" }}>
              Detected {preview.rows_parsed} trades · columns:{" "}
              <span className="font-mono">
                {Object.entries(preview.detected_mapping).map(([k, v]) => `${k}←${v}`).join(", ")}
              </span>
            </div>
            {preview.warnings.length > 0 && (
              <div className="text-[10px]" style={{ color: "var(--gold)" }}>
                {preview.warnings.slice(0, 5).join(" · ")}
              </div>
            )}
            <label className="flex items-start gap-2 text-xs" style={{ color: "var(--ink-2)" }}>
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" />
              I consent to this journal being analyzed for behavioral patterns
              and stored (encrypted, private to me) until I delete it.
            </label>
            <button type="button" onClick={analyze} disabled={!consent || busy}
              className="self-start rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50"
              style={{ background: "var(--steel)", color: "var(--ground)" }}>
              Analyze journal
            </button>
          </>
        )}
        {error && <span className="text-xs" style={{ color: "var(--loss)" }}>{error}</span>}
        {journals.length > 0 && (
          <div className="flex flex-wrap gap-2 border-t pt-3" style={{ borderColor: "var(--border)" }}>
            {journals.map((j) => (
              <span key={j.id} className="flex items-center gap-1 rounded-lg px-2.5 py-1 text-[10px]"
                    style={{ background: "color-mix(in srgb, var(--steel) 8%, transparent)" }}>
                <button type="button" onClick={() => open(j.id)} className="hover:underline">
                  {j.filename} · {j.row_count} trades
                </button>
                <button type="button" onClick={() => remove(j.id)} aria-label={`Delete ${j.filename}`}
                        style={{ color: "var(--loss)" }}>✕</button>
              </span>
            ))}
          </div>
        )}
      </section>

      {report && p && (
        <>
          <div className="flex items-center gap-3">
            <span className="text-xs" style={{ color: "var(--ink-3)" }}>
              {report.filename} · {report.row_count} trades
            </span>
            <a
              className="text-xs underline"
              style={{ color: "var(--steel)" }}
              href={`${API}/v1/shadow/journals/${report.id}/report.pdf?access_token=${encodeURIComponent(getToken() ?? "")}`}
            >
              Export PDF
            </a>
          </div>
          {/* profile stats */}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {[
              ["Closed trades", String(p.closed), null],
              ["Win rate", p.win_rate != null ? `${(p.win_rate * 100).toFixed(0)}%` : "—", null],
              ["Avg holding", p.avg_holding_days != null ? `${p.avg_holding_days}d` : "—", null],
              ["Win/loss ratio", p.pnl_ratio != null ? String(p.pnl_ratio) : "—", null],
              ["Max drawdown", p.max_drawdown != null ? `$${p.max_drawdown.toLocaleString()}` : "—", null],
            ].map(([label, value]) => (
              <div key={label as string} className="glass flex flex-col gap-1 p-4">
                <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>{label}</span>
                <span className="font-mono text-xl">{value}</span>
              </div>
            ))}
          </div>

          {/* diagnostics */}
          <section className="glass flex flex-col gap-3 p-5">
            <h2 className="text-sm font-semibold">Behavioral patterns</h2>
            <p className="text-[10px]" style={{ color: "var(--ink-3)" }}>
              Patterns are common, measurable, and changeable — every verdict
              shows its evidence.
            </p>
            {Object.entries(p.diagnostics).map(([key, d]) => (
              <div key={key} className="flex flex-col gap-1 rounded-xl p-3"
                   style={{ background: "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
                <div className="flex items-center gap-2 text-sm">
                  <span className="font-semibold">{DIAG_COPY[key]?.label ?? key}</span>
                  <span className="rounded-full px-2 py-0.5 text-[9px] font-bold tracking-wider"
                    style={d.detected == null
                      ? { color: "var(--ink-3)", background: "color-mix(in srgb, var(--ink-3) 12%, transparent)" }
                      : d.detected
                        ? { color: "var(--gold)", background: "color-mix(in srgb, var(--gold) 14%, transparent)" }
                        : { color: "var(--gain)", background: "color-mix(in srgb, var(--gain) 12%, transparent)" }}>
                    {d.detected == null ? "INSUFFICIENT DATA" : d.detected ? "PATTERN FOUND" : "NOT DETECTED"}
                  </span>
                </div>
                <span className="text-xs" style={{ color: "var(--ink-2)" }}>{d.note}</span>
                <span className="font-mono text-[10px]" style={{ color: "var(--ink-3)" }}>
                  {Object.entries(d)
                    .filter(([k, v]) => !["detected", "note"].includes(k) && v != null)
                    .map(([k, v]) => `${k.replaceAll("_", " ")}: ${v}`)
                    .join(" · ")}
                </span>
                {d.detected && (
                  <span className="text-xs" style={{ color: "var(--steel)" }}>
                    {DIAG_COPY[key]?.improve}
                  </span>
                )}
              </div>
            ))}
          </section>

          {/* Harmony adherence */}
          {a && (
            <section className="glass flex flex-col gap-3 p-5">
              <h2 className="text-sm font-semibold">Your trades vs the research desk</h2>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {([["Traded with a signal", a.agreed], ["Traded against a signal", a.overrode],
                   ["No signal on the book", a.off_book]] as const).map(([label, b]) => (
                  <div key={label} className="flex flex-col gap-1 rounded-xl p-3"
                       style={{ background: "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
                    <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>{label}</span>
                    <span className="font-mono text-lg">{b.trades} trades</span>
                    <span className="font-mono text-xs">
                      <Pnl v={b.realized_pnl} />
                      {b.win_rate != null && <span style={{ color: "var(--ink-3)" }}> · {(b.win_rate * 100).toFixed(0)}% wins</span>}
                    </span>
                  </div>
                ))}
              </div>
              <p className="text-[10px]" style={{ color: "var(--ink-3)" }}>
                {a.signals_not_acted_on} signal{a.signals_not_acted_on === 1 ? "" : "s"} in this
                period were never acted on. {a.note}
              </p>
            </section>
          )}
        </>
      )}
      <Disclaimer backtest />
    </div>
  );
}
