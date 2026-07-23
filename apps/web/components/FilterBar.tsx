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

export default function FilterBar({
  criteriaUrl = "/v1/ideas/criteria",
  onChange,
  presetSlot,
}: {
  criteriaUrl?: string;
  onChange: (queryString: string) => void;
  presetSlot?: React.ReactNode;
}) {
  const [criteria, setCriteria] = useState<Criterion[] | null>(null);
  const [values, setValues] = useState<Values>(readURL);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    authFetch(criteriaUrl)
      .then((r) => r.json())
      .then((d) => setCriteria(d.criteria ?? []))
      .catch(() => setCriteria([]));
  }, [criteriaUrl]);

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
        {presetSlot}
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
