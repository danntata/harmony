"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Disclaimer from "../../components/Disclaimer";
import { authFetch, getToken } from "../../lib/auth";

/** SIH-A: the one door. Paste a strategy or upload a document / Pine / image;
 *  Harmony extracts it into a structured, editable StrategySpec. The scanner
 *  (SIH-B) will consume these to find markets that fit the edge. */

type Concepts = {
  levels: string[]; sessions: string[]; entries: string[];
  indicators: string[]; classes: string[];
};

type Spec = {
  id?: string; title: string; source_kind: string; summary: string;
  key_levels: string[]; entry_logic: string; confirmation: string | null;
  direction_bias: string | null; applicable_classes: string[];
  applicable_sessions: string[]; rr_target: number | null;
  extraction_confidence: number | null; needs_review: boolean;
  version?: number;
};

const CLASS_LABELS: Record<string, string> = {
  fx: "Forex", metal: "Metals", index: "Indices", crypto: "Crypto",
  equity: "Equities", option: "Options",
};

function Chips({ items, label }: { items: string[]; label: string }) {
  if (!items?.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-[10px] uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>{label}</span>
      {items.map((i) => (
        <span key={i} className="rounded-full px-2 py-0.5 text-[10px] font-mono"
              style={{ background: "color-mix(in srgb, var(--steel) 12%, transparent)", color: "var(--ink-1)" }}>
          {CLASS_LABELS[i] ?? i.replaceAll("_", " ")}
        </span>
      ))}
    </div>
  );
}

export default function StrategyHubPage() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [filename, setFilename] = useState("strategy.txt");
  const [fileB64, setFileB64] = useState<string | null>(null);
  const [sourceKind, setSourceKind] = useState<string | null>(null);
  const [draft, setDraft] = useState<Spec | null>(null);
  const [concepts, setConcepts] = useState<Concepts | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [specs, setSpecs] = useState<Spec[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [scan, setScan] = useState<{
    id: string; spec_title: string; status: string;
    progress_done: number; progress_total: number;
    results: { ticker: string; asset_class: string; score: number; reasons: string[]; at_levels: string[] }[] | null;
    error: string | null;
  } | null>(null);
  const [scanning, setScanning] = useState<string | null>(null);

  const load = useCallback(() => {
    authFetch("/v1/strategy-hub/specs").then((r) => r.json())
      .then((d) => setSpecs(d.items ?? [])).catch(() => {});
  }, []);
  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    setError(null);
    if (f.size > 8 * 1024 * 1024) { setError("file too large (8 MB max)"); return; }
    const buf = await f.arrayBuffer();
    const b64 = btoa(String.fromCharCode(...new Uint8Array(buf)));
    setFileB64(b64); setFilename(f.name); setText(""); setSourceKind(null);
  }

  function body(overrides?: Record<string, unknown>) {
    return {
      ...(fileB64 ? { file_b64: fileB64 } : { text }),
      filename, source_kind: sourceKind,
      title: draft?.title, ...(overrides ? { overrides } : {}),
    };
  }

  async function preview() {
    setBusy(true); setError(null); setSaved(null);
    const res = await authFetch("/v1/strategy-hub/preview", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body()),
    });
    const b = await res.json();
    setBusy(false);
    if (!res.ok) { setError(typeof b.detail === "string" ? b.detail : "could not read that"); return; }
    setDraft(b.draft_spec); setConcepts(b.concepts); setWarnings(b.warnings ?? []);
  }

  async function save() {
    if (!draft) return;
    setBusy(true); setError(null);
    // persist with any edits the user made to the draft
    const overrides = {
      title: draft.title, summary: draft.summary, key_levels: draft.key_levels,
      entry_logic: draft.entry_logic, direction_bias: draft.direction_bias,
      applicable_classes: draft.applicable_classes,
      applicable_sessions: draft.applicable_sessions, rr_target: draft.rr_target,
      needs_review: false,
    };
    const res = await authFetch("/v1/strategy-hub/specs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body(overrides)),
    });
    const b = await res.json();
    setBusy(false);
    if (!res.ok) { setError(typeof b.detail === "string" ? b.detail : "save failed"); return; }
    setSaved(b.title); setDraft(null); setConcepts(null); setText(""); setFileB64(null);
    load();
  }

  async function remove(id: string) {
    await authFetch(`/v1/strategy-hub/specs/${id}`, { method: "DELETE" });
    load();
  }

  async function runScan(specId: string) {
    setScanning(specId); setScan(null); setError(null);
    const res = await authFetch("/v1/scans", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ spec_id: specId }),
    });
    const b = await res.json();
    if (!res.ok) { setScanning(null); setError(typeof b.detail === "string" ? b.detail : "scan failed"); return; }
    // poll the scan row until terminal, rendering the live leaderboard
    const id = b.id;
    for (let i = 0; i < 60; i++) {
      const r = await authFetch(`/v1/scans/${id}`).then((x) => x.json());
      setScan(r);
      if (r.status === "completed" || r.status === "failed") break;
      await new Promise((res2) => setTimeout(res2, 1500));
    }
    setScanning(null);
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="glass px-5 py-3">
        <h1 className="font-display text-2xl">Strategy Hub</h1>
        <p className="text-xs" style={{ color: "var(--ink-3)" }}>
          Bring your edge — a document, a Pine script, a screenshot, or just
          paste it. Harmony extracts it into a structured strategy you can
          review, then scan the market for instruments that fit it.
        </p>
      </div>

      {/* input */}
      <section className="glass flex flex-col gap-3 p-5">
        <textarea
          value={text}
          onChange={(e) => { setText(e.target.value); setFileB64(null); }}
          placeholder="Paste a strategy, a Pine script, or your notes…"
          className="glass min-h-[120px] w-full rounded-xl p-3 font-mono text-xs"
          style={{ border: "1px solid var(--border)", background: "transparent" }}
        />
        <div className="flex flex-wrap items-center gap-3">
          <input type="file" accept=".pdf,.docx,.md,.txt,.pine,.png,.jpg,.jpeg,.webp"
                 onChange={onFile} className="text-xs" aria-label="Upload strategy file" />
          <button type="button" onClick={preview} disabled={busy || (!text && !fileB64)}
            className="ml-auto rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50"
            style={{ background: "var(--steel)", color: "var(--ground)" }}>
            {busy ? "Reading…" : "Extract strategy"}
          </button>
        </div>
        {fileB64 && <span className="text-xs" style={{ color: "var(--ink-2)" }}>📎 {filename}</span>}
        {error && <span className="text-xs" style={{ color: "var(--loss)" }}>{error}</span>}
        {saved && <span className="text-xs" style={{ color: "var(--gain)" }}>Saved “{saved}”.</span>}
      </section>

      {/* draft spec — editable review before saving */}
      {draft && (
        <section className="glass flex flex-col gap-3 p-5">
          <div className="flex items-center gap-2">
            <input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              className="glass flex-1 rounded-lg px-3 py-1.5 text-sm font-semibold"
              style={{ border: "1px solid var(--border)", background: "transparent" }} />
            <span className="rounded-full px-2 py-0.5 text-[10px] font-bold tracking-wider"
              style={draft.needs_review
                ? { color: "var(--gold)", background: "color-mix(in srgb, var(--gold) 14%, transparent)" }
                : { color: "var(--gain)", background: "color-mix(in srgb, var(--gain) 12%, transparent)" }}>
              {draft.needs_review ? "REVIEW ME" : "LOOKS GOOD"}
            </span>
            <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>
              {draft.extraction_confidence != null ? `${Math.round(draft.extraction_confidence * 100)}% confident` : ""}
            </span>
          </div>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>{draft.summary}</p>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            <Chips items={draft.key_levels} label="Key levels" />
            <Chips items={draft.applicable_classes} label="Markets" />
            <Chips items={draft.applicable_sessions} label="Sessions" />
            <Chips items={[draft.entry_logic, draft.confirmation ?? "", draft.direction_bias ?? ""].filter(Boolean)} label="Logic" />
          </div>
          <div className="flex flex-wrap items-center gap-4 font-mono text-xs" style={{ color: "var(--ink-2)" }}>
            {draft.rr_target != null && <span>target {draft.rr_target}R</span>}
            <span style={{ color: "var(--ink-3)" }}>source: {draft.source_kind}</span>
          </div>
          <p className="text-[10px]" style={{ color: "var(--ink-3)" }}>
            Correct anything the extractor got wrong (title above), then save.
            {concepts && !Object.values(concepts).some((v) => v.length)
              ? " ⚠ No recognized concepts — this strategy is sparse."
              : ""}
            {warnings.map((w) => ` · ${w}`)}
          </p>
          <button type="button" onClick={save} disabled={busy}
            className="self-start rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50"
            style={{ background: "var(--gold)", color: "var(--ground)" }}>
            Save strategy
          </button>
        </section>
      )}

      {/* saved specs */}
      {specs.length > 0 && (
        <section className="glass flex flex-col gap-2 p-5">
          <h2 className="text-sm font-semibold">Your strategies</h2>
          {specs.map((s) => (
            <div key={s.id} className="flex items-center gap-3 rounded-xl p-3"
                 style={{ background: "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
              <div className="flex flex-col">
                <span className="text-sm font-semibold">{s.title}</span>
                <span className="text-[11px]" style={{ color: "var(--ink-3)" }}>
                  {s.entry_logic.replaceAll("_", " ")} · {s.applicable_classes.map((c) => CLASS_LABELS[c] ?? c).join(", ")}
                  {s.rr_target != null ? ` · ${s.rr_target}R` : ""}
                </span>
              </div>
              {s.needs_review && (
                <span className="rounded-full px-2 py-0.5 text-[9px] font-bold tracking-wider"
                      style={{ color: "var(--gold)", background: "color-mix(in srgb, var(--gold) 14%, transparent)" }}>
                  REVIEW
                </span>
              )}
              <button type="button" onClick={() => runScan(s.id!)} disabled={!!scanning}
                className="ml-auto rounded-lg px-3 py-1 text-xs font-semibold disabled:opacity-50"
                style={{ background: "color-mix(in srgb, var(--steel) 22%, transparent)", color: "var(--ink-1)" }}>
                {scanning === s.id ? "Scanning…" : "Scan market"}
              </button>
              <button type="button" onClick={() => remove(s.id!)} aria-label={`Delete ${s.title}`}
                      style={{ color: "var(--loss)" }}>✕</button>
            </div>
          ))}
        </section>
      )}

      {/* scan leaderboard */}
      {scan && (
        <section className="glass flex flex-col gap-2 p-5">
          <div className="flex items-center gap-3">
            <h2 className="text-sm font-semibold">Market scan · {scan.spec_title}</h2>
            <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>
              {scan.status === "running"
                ? `scanning ${scan.progress_done}/${scan.progress_total}…`
                : scan.status === "failed" ? `failed: ${scan.error}`
                : `${scan.results?.length ?? 0} markets ranked`}
            </span>
            {scan.status === "completed" && (
              <a href={`/mission-control/${scan.id}`} className="ml-auto text-xs font-semibold underline"
                 style={{ color: "var(--gold)" }}>
                Open in Mission Control → debate the top 5
              </a>
            )}
          </div>
          {scan.results && scan.results.length > 0 && (
            <div className="flex flex-col gap-1.5">
              {scan.results.slice(0, 12).map((m, i) => (
                <div key={m.ticker} className="flex items-center gap-3 rounded-xl p-2.5"
                     style={{ background: i < 5 ? "color-mix(in srgb, var(--gold) 8%, transparent)" : "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
                  <span className="w-6 text-center font-mono text-xs" style={{ color: "var(--ink-3)" }}>{i + 1}</span>
                  <a href={`/research/${m.ticker}`} className="font-mono text-sm font-bold hover:underline w-20">{m.ticker}</a>
                  {/* fit meter */}
                  <div className="h-2 flex-1 overflow-hidden rounded-full" style={{ background: "var(--border)" }}>
                    <div className="h-full rounded-full"
                         style={{ width: `${Math.min(100, m.score)}%`,
                                  background: m.score >= 65 ? "var(--gain)" : m.score >= 40 ? "var(--gold)" : "var(--loss)" }} />
                  </div>
                  <span className="w-10 text-right font-mono text-sm">{Math.round(m.score)}</span>
                  <span className="hidden w-64 truncate text-[10px] md:block" style={{ color: "var(--ink-3)" }}
                        title={m.reasons.join(" · ")}>
                    {m.reasons[0] ?? "—"}
                  </span>
                  {i < 5 && (
                    <span className="rounded-full px-2 py-0.5 text-[9px] font-bold tracking-wider"
                          style={{ color: "var(--gold)", background: "color-mix(in srgb, var(--gold) 16%, transparent)" }}>
                      TOP 5
                    </span>
                  )}
                </div>
              ))}
              <p className="mt-1 text-[10px]" style={{ color: "var(--ink-3)" }}>
                The top 5 will escalate to the full multi-agent debate + validation
                (Mission Control, next). Fit is a structural match to the strategy —
                not a prediction.
              </p>
            </div>
          )}
        </section>
      )}
      <Disclaimer />
    </div>
  );
}
