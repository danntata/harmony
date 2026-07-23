"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { authFetch } from "../lib/auth";

// PS-D: the one filter-bar. Reads its grammar from the API (single source of
// truth), keeps ALL state in the URL (shareable, back-button-safe), and hands
// the parent a query string to fetch with. Reused across every filterable list.

export type Criterion = {
  field: string;
  type:
    | "symbol_multi" | "enum_multi" | "enum" | "int_range" | "float_range"
    | "float_min" | "float_max" | "date_window" | "bool";
  label: string;
  options?: string[];
  min?: number;
  max?: number;
};

type Values = Record<string, string>;

// which URL params a criterion owns (so Clear / chips know the full set)
function paramsFor(c: Criterion): string[] {
  switch (c.type) {
    case "int_range":
    case "float_range":
      return [`${c.field}_gte`, `${c.field}_lte`];
    case "float_min":
      return [`${c.field}_gte`];
    case "float_max":
      return [`${c.field}_lte`];
    default:
      return [c.field];
  }
}

function readURL(): Values {
  if (typeof window === "undefined") return {};
  const out: Values = {};
  new URLSearchParams(window.location.search).forEach((v, k) => { out[k] = v; });
  return out;
}

type Preset = { id: string; name: string; query: string; pinned: boolean; alert: boolean };

export default function FilterBar({
  criteriaUrl = "/v1/ideas/criteria",
  entity = "signals",
  onChange,
}: {
  criteriaUrl?: string;
  entity?: string;
  onChange: (queryString: string) => void;
}) {
  const [criteria, setCriteria] = useState<Criterion[] | null>(null);
  const [values, setValues] = useState<Values>(readURL);
  const [open, setOpen] = useState(false);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [presetsOpen, setPresetsOpen] = useState(false);

  useEffect(() => {
    authFetch(criteriaUrl)
      .then((r) => r.json())
      .then((d) => setCriteria(d.criteria ?? []))
      .catch(() => setCriteria([]));
  }, [criteriaUrl]);

  const loadPresets = useCallback(() => {
    authFetch(`/v1/presets?entity=${entity}`)
      .then((r) => r.json())
      .then((d) => setPresets(d.items ?? []))
      .catch(() => {});
  }, [entity]);
  useEffect(() => { loadPresets(); }, [loadPresets]);

  // reserved (non-filter) params we must preserve when rewriting the URL
  const RESERVED = useMemo(() => new Set(["status", "limit", "ticker", "preset"]), []);

  const serialize = useCallback((v: Values): string => {
    const sp = new URLSearchParams();
    // keep reserved params that are currently in the URL
    const cur = new URLSearchParams(typeof window !== "undefined" ? window.location.search : "");
    RESERVED.forEach((r) => { const x = cur.get(r); if (x) sp.set(r, x); });
    Object.entries(v).forEach(([k, val]) => { if (val !== "" && val != null && !RESERVED.has(k)) sp.set(k, val); });
    return sp.toString();
  }, [RESERVED]);

  // push to URL + notify parent whenever values change
  const apply = useCallback((next: Values) => {
    setValues(next);
    const qs = serialize(next);
    if (typeof window !== "undefined") {
      const url = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
      window.history.replaceState(null, "", url);
    }
    onChange(qs);
  }, [onChange, serialize]);

  // fire once on mount so the parent picks up any URL-preloaded filters
  useEffect(() => { onChange(serialize(readURL())); /* eslint-disable-next-line */ }, []);

  if (!criteria) return null;

  function set(k: string, val: string) {
    const next = { ...values };
    if (val === "") delete next[k]; else next[k] = val;
    apply(next);
  }
  function toggleEnum(field: string, opt: string) {
    const cur = (values[field] ?? "").split(",").filter(Boolean);
    const has = cur.includes(opt);
    const nextArr = has ? cur.filter((x) => x !== opt) : [...cur, opt];
    set(field, nextArr.join(","));
  }
  function clearAll() {
    const cleared: Values = {};
    apply(cleared);
  }
  function copyLink() {
    if (typeof window !== "undefined") navigator.clipboard?.writeText(window.location.href).catch(() => {});
  }

  function applyPreset(p: Preset) {
    const next: Values = {};
    new URLSearchParams(p.query).forEach((v, k) => { if (!RESERVED.has(k)) next[k] = v; });
    apply(next);
    setPresetsOpen(false);
  }
  async function savePreset() {
    const name = typeof window !== "undefined" ? window.prompt("Name this filter preset:") : null;
    if (!name) return;
    const query = serialize(values)
      .split("&").filter((kv) => kv && !["status=", "limit=", "ticker=", "preset="].some((r) => kv.startsWith(r)))
      .join("&");
    await authFetch("/v1/presets", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, query, entity }),
    });
    loadPresets();
  }
  async function patchPreset(id: string, patch: Partial<Preset>) {
    await authFetch(`/v1/presets/${id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch),
    });
    loadPresets();
  }
  async function deletePreset(id: string) {
    await authFetch(`/v1/presets/${id}`, { method: "DELETE" });
    loadPresets();
  }

  const activeParams = Object.keys(values).filter((k) => !RESERVED.has(k) && values[k] !== "");
  const activeCount = activeParams.length;

  return (
    <div className="glass flex flex-col gap-2 px-4 py-2.5">
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-sm"
          style={{ border: "1px solid var(--border)", color: "var(--ink-2)" }}
        >
          <span aria-hidden>⚙</span> Filters
          {activeCount > 0 && (
            <span className="rounded-full px-1.5 text-[10px] font-bold"
                  style={{ background: "var(--steel)", color: "var(--ground)" }}>
              {activeCount}
            </span>
          )}
        </button>
        {/* active chips */}
        <div className="flex flex-1 flex-wrap items-center gap-1">
          {activeParams.map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => set(k, "")}
              className="rounded-full px-2 py-0.5 text-[11px]"
              style={{ background: "color-mix(in srgb, var(--steel) 16%, transparent)", color: "var(--ink-2)" }}
              title="remove"
            >
              {k.replace(/_/g, " ")}: {values[k]} ✕
            </button>
          ))}
        </div>
        {/* saved presets */}
        <div className="relative">
          <button type="button" onClick={() => setPresetsOpen((o) => !o)}
            className="flex items-center gap-1 rounded-lg px-2.5 py-1 text-sm"
            style={{ border: "1px solid var(--border)", color: "var(--ink-2)" }}>
            ★ Presets{presets.length > 0 && ` (${presets.length})`}
          </button>
          {presetsOpen && (
            <div className="glass absolute right-0 z-50 mt-1 flex w-72 flex-col gap-1 rounded-xl p-2 shadow-lg"
                 style={{ border: "1px solid var(--border)" }}>
              {presets.length === 0 && (
                <p className="px-2 py-1 text-xs" style={{ color: "var(--ink-3)" }}>No saved presets yet.</p>
              )}
              {presets.map((p) => (
                <div key={p.id} className="flex items-center gap-1 rounded-lg px-2 py-1 text-sm"
                     style={{ background: "color-mix(in srgb, var(--steel) 8%, transparent)" }}>
                  <button type="button" onClick={() => applyPreset(p)}
                    className="flex-1 truncate text-left hover:underline" title={p.query}>
                    {p.pinned && <span style={{ color: "var(--gold)" }}>★ </span>}{p.name}
                  </button>
                  <button type="button" onClick={() => patchPreset(p.id, { pinned: !p.pinned })}
                    title={p.pinned ? "Unpin" : "Pin to top"} className="px-1 text-xs"
                    style={{ color: p.pinned ? "var(--gold)" : "var(--ink-3)" }}>📌</button>
                  <button type="button" onClick={() => patchPreset(p.id, { alert: !p.alert })}
                    title={p.alert ? "Alerts on — notify on new matches" : "Enable match alerts"} className="px-1 text-xs"
                    style={{ color: p.alert ? "var(--steel)" : "var(--ink-3)" }}>🔔</button>
                  <button type="button" onClick={() => deletePreset(p.id)} title="Delete"
                    className="px-1 text-xs" style={{ color: "var(--ink-3)" }}>✕</button>
                </div>
              ))}
              <button type="button" onClick={savePreset}
                className="mt-1 rounded-lg px-2 py-1.5 text-sm font-semibold"
                style={{ background: "var(--steel)", color: "var(--ground)" }}>
                + Save current filter
              </button>
            </div>
          )}
        </div>
        {activeCount > 0 && (
          <button type="button" onClick={clearAll} className="text-xs underline" style={{ color: "var(--ink-3)" }}>
            Clear
          </button>
        )}
        <button type="button" onClick={copyLink} className="text-xs underline" style={{ color: "var(--ink-3)" }}
                title="Copy a shareable link to this filtered view">
          Copy link
        </button>
      </div>

      {open && (
        <div className="grid grid-cols-2 gap-x-5 gap-y-2 border-t pt-3 sm:grid-cols-3"
             style={{ borderColor: "var(--border)" }}>
          {criteria.map((c) => (
            <div key={c.field} className="flex flex-col gap-1">
              <label className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
                {c.label}
              </label>
              {c.type === "symbol_multi" && (
                <input
                  value={values[c.field] ?? ""}
                  onChange={(e) => set(c.field, e.target.value.toUpperCase())}
                  placeholder="EURUSD, NVDA…"
                  className="rounded-lg bg-transparent px-2 py-1 text-sm"
                  style={{ border: "1px solid var(--border)", color: "var(--ink)" }}
                />
              )}
              {(c.type === "enum_multi") && (
                <div className="flex flex-wrap gap-1">
                  {c.options?.map((opt) => {
                    const on = (values[c.field] ?? "").split(",").includes(opt);
                    return (
                      <button key={opt} type="button" onClick={() => toggleEnum(c.field, opt)}
                        className="rounded-full px-2 py-0.5 text-[11px]"
                        style={{
                          border: "1px solid var(--border)",
                          background: on ? "var(--steel)" : "transparent",
                          color: on ? "var(--ground)" : "var(--ink-2)",
                        }}>
                        {opt}
                      </button>
                    );
                  })}
                </div>
              )}
              {c.type === "enum" && (
                <select value={values[c.field] ?? ""} onChange={(e) => set(c.field, e.target.value)}
                  className="rounded-lg bg-transparent px-2 py-1 text-sm"
                  style={{ border: "1px solid var(--border)", color: "var(--ink)" }}>
                  <option value="">any</option>
                  {c.options?.map((o) => <option key={o} value={o}>{o}</option>)}
                </select>
              )}
              {c.type === "date_window" && (
                <select value={values[c.field] ?? ""} onChange={(e) => set(c.field, e.target.value)}
                  className="rounded-lg bg-transparent px-2 py-1 text-sm"
                  style={{ border: "1px solid var(--border)", color: "var(--ink)" }}>
                  <option value="">any time</option>
                  {c.options?.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
                </select>
              )}
              {(c.type === "int_range" || c.type === "float_range") && (
                <div className="flex items-center gap-1">
                  <input type="number" step={c.type === "int_range" ? 1 : "any"} min={c.min} max={c.max}
                    value={values[`${c.field}_gte`] ?? ""} placeholder="min"
                    onChange={(e) => set(`${c.field}_gte`, e.target.value)}
                    className="w-full rounded-lg bg-transparent px-2 py-1 text-sm"
                    style={{ border: "1px solid var(--border)", color: "var(--ink)" }} />
                  <span style={{ color: "var(--ink-3)" }}>–</span>
                  <input type="number" step={c.type === "int_range" ? 1 : "any"} min={c.min} max={c.max}
                    value={values[`${c.field}_lte`] ?? ""} placeholder="max"
                    onChange={(e) => set(`${c.field}_lte`, e.target.value)}
                    className="w-full rounded-lg bg-transparent px-2 py-1 text-sm"
                    style={{ border: "1px solid var(--border)", color: "var(--ink)" }} />
                </div>
              )}
              {c.type === "float_min" && (
                <input type="number" step="any" value={values[`${c.field}_gte`] ?? ""} placeholder="≥"
                  onChange={(e) => set(`${c.field}_gte`, e.target.value)}
                  className="rounded-lg bg-transparent px-2 py-1 text-sm"
                  style={{ border: "1px solid var(--border)", color: "var(--ink)" }} />
              )}
              {c.type === "float_max" && (
                <input type="number" step="any" value={values[`${c.field}_lte`] ?? ""} placeholder="≤"
                  onChange={(e) => set(`${c.field}_lte`, e.target.value)}
                  className="rounded-lg bg-transparent px-2 py-1 text-sm"
                  style={{ border: "1px solid var(--border)", color: "var(--ink)" }} />
              )}
              {c.type === "bool" && (
                <select value={values[c.field] ?? ""} onChange={(e) => set(c.field, e.target.value)}
                  className="rounded-lg bg-transparent px-2 py-1 text-sm"
                  style={{ border: "1px solid var(--border)", color: "var(--ink)" }}>
                  <option value="">any</option>
                  <option value="true">yes</option>
                  <option value="false">no</option>
                </select>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
