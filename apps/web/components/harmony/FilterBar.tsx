"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { authFetch } from "../../lib/auth";

/* The one filter bar, in Harmony markup.

   Grammar comes from the API (GET /v1/ideas/criteria) so the server and this
   control cannot disagree about field names. All state lives in the URL, which
   is what makes a filtered view shareable and the back button meaningful. */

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
type Preset = { id: string; name: string; query: string; pinned: boolean; alert: boolean };

const RESERVED = new Set(["status", "limit", "ticker", "preset", "view"]);

function readURL(): Values {
  if (typeof window === "undefined") return {};
  const out: Values = {};
  new URLSearchParams(window.location.search).forEach((v, k) => { out[k] = v; });
  return out;
}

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
      .then((r) => (r.ok ? r.json() : { criteria: [] }))
      .then((d) => setCriteria(d.criteria ?? []))
      .catch(() => setCriteria([]));
  }, [criteriaUrl]);

  const loadPresets = useCallback(() => {
    authFetch(`/v1/presets?entity=${entity}`)
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setPresets(d.items ?? []))
      .catch(() => {});
  }, [entity]);
  useEffect(() => { loadPresets(); }, [loadPresets]);

  const serialize = useCallback((v: Values): string => {
    const sp = new URLSearchParams();
    const cur = new URLSearchParams(
      typeof window !== "undefined" ? window.location.search : "",
    );
    RESERVED.forEach((r) => { const x = cur.get(r); if (x) sp.set(r, x); });
    Object.entries(v).forEach(([k, val]) => {
      if (val !== "" && val != null && !RESERVED.has(k)) sp.set(k, val);
    });
    return sp.toString();
  }, []);

  const apply = useCallback((next: Values) => {
    setValues(next);
    const qs = serialize(next);
    if (typeof window !== "undefined") {
      window.history.replaceState(
        null, "", qs ? `${window.location.pathname}?${qs}` : window.location.pathname,
      );
    }
    onChange(qs);
  }, [onChange, serialize]);

  // Fire once so a URL-preloaded filter is honoured on first paint.
  useEffect(() => { onChange(serialize(readURL())); /* eslint-disable-next-line */ }, []);

  const activeParams = useMemo(
    () => Object.keys(values).filter((k) => !RESERVED.has(k) && values[k] !== ""),
    [values],
  );

  if (!criteria) return null;

  function set(k: string, val: string) {
    const next = { ...values };
    if (val === "") delete next[k]; else next[k] = val;
    apply(next);
  }
  function toggleEnum(field: string, opt: string) {
    const cur = (values[field] ?? "").split(",").filter(Boolean);
    const next = cur.includes(opt) ? cur.filter((x) => x !== opt) : [...cur, opt];
    set(field, next.join(","));
  }
  function applyPreset(p: Preset) {
    const next: Values = {};
    new URLSearchParams(p.query).forEach((v, k) => { if (!RESERVED.has(k)) next[k] = v; });
    apply(next);
    setPresetsOpen(false);
  }
  async function savePreset() {
    const name = window.prompt("Name this filter:");
    if (!name) return;
    await authFetch("/v1/presets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, query: serialize(values), entity }),
    });
    loadPresets();
  }
  async function patchPreset(id: string, patch: Partial<Preset>) {
    await authFetch(`/v1/presets/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    loadPresets();
  }
  async function deletePreset(id: string) {
    await authFetch(`/v1/presets/${id}`, { method: "DELETE" });
    loadPresets();
  }

  return (
    <div className="card" style={{ padding: "var(--sp-3) var(--sp-4)" }}>
      <div className="row gap-2 row--wrap">
        <button
          type="button"
          className="btn btn--sm"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
        >
          Filters
          {activeParams.length > 0 ? (
            <span className="rail__badge" style={{ marginLeft: "var(--sp-2)" }}>
              {activeParams.length}
            </span>
          ) : null}
        </button>

        <div className="row gap-1 row--wrap" style={{ flex: 1, minWidth: 0 }}>
          {activeParams.map((k) => (
            <button
              key={k}
              type="button"
              className="chip"
              aria-pressed="true"
              onClick={() => set(k, "")}
              title="Remove this filter"
            >
              {k.replace(/_/g, " ")}: {values[k]} ✕
            </button>
          ))}
        </div>

        <div style={{ position: "relative" }}>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => setPresetsOpen((o) => !o)}
            aria-expanded={presetsOpen}
          >
            Presets{presets.length ? ` (${presets.length})` : ""}
          </button>
          {presetsOpen ? (
            <div
              className="palette"
              role="region"
              aria-label="Saved filters"
              style={{
                position: "absolute", right: 0, top: "calc(100% + var(--sp-2))",
                width: "min(20rem, 88vw)", zIndex: "var(--z-overlay)", padding: "var(--sp-2)",
              }}
            >
              {presets.length === 0 ? (
                <p className="t-2xs dim" style={{ padding: "var(--sp-2)" }}>
                  No saved filters yet.
                </p>
              ) : (
                presets.map((p) => (
                  <div className="row gap-1" key={p.id} style={{ padding: "var(--sp-1) 0" }}>
                    <button
                      type="button"
                      className="btn btn--ghost btn--sm truncate"
                      style={{ flex: 1, justifyContent: "flex-start" }}
                      onClick={() => applyPreset(p)}
                      title={p.query}
                    >
                      {p.pinned ? "★ " : ""}{p.name}
                    </button>
                    <button
                      type="button" className="btn btn--ghost btn--sm"
                      onClick={() => patchPreset(p.id, { pinned: !p.pinned })}
                      title={p.pinned ? "Unpin" : "Pin"}
                    >Pin</button>
                    <button
                      type="button" className="btn btn--ghost btn--sm"
                      onClick={() => patchPreset(p.id, { alert: !p.alert })}
                      title={p.alert ? "Alerts on" : "Alert me on new matches"}
                      aria-pressed={p.alert}
                    >{p.alert ? "🔔" : "Alert"}</button>
                    <button
                      type="button" className="btn btn--ghost btn--sm"
                      onClick={() => deletePreset(p.id)} title="Delete"
                    >✕</button>
                  </div>
                ))
              )}
              <button
                type="button"
                className="btn btn--primary btn--sm btn--block mt-2"
                onClick={savePreset}
              >
                Save current filter
              </button>
            </div>
          ) : null}
        </div>

        {activeParams.length > 0 ? (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => apply({})}>
            Clear
          </button>
        ) : null}
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          onClick={() => navigator.clipboard?.writeText(window.location.href).catch(() => {})}
          title="Copy a shareable link to this filtered view"
        >
          Copy link
        </button>
      </div>

      {open ? (
        <div
          className="grid g-auto-sm gap-4 mt-4"
          style={{ borderTop: "1px solid var(--border)", paddingTop: "var(--sp-4)" }}
        >
          {criteria.map((c) => (
            <div className="col gap-2" key={c.field}>
              <label className="label" htmlFor={`f-${c.field}`}>{c.label}</label>

              {c.type === "symbol_multi" ? (
                <div className="field">
                  <input
                    id={`f-${c.field}`}
                    className="field__input"
                    value={values[c.field] ?? ""}
                    onChange={(e) => set(c.field, e.target.value.toUpperCase())}
                    placeholder="EURUSD, NVDA…"
                  />
                </div>
              ) : null}

              {c.type === "enum_multi" ? (
                <div className="row row--wrap gap-1">
                  {c.options?.map((o) => (
                    <button
                      key={o}
                      type="button"
                      className="chip"
                      aria-pressed={(values[c.field] ?? "").split(",").includes(o)}
                      onClick={() => toggleEnum(c.field, o)}
                    >
                      {o}
                    </button>
                  ))}
                </div>
              ) : null}

              {c.type === "enum" || c.type === "date_window" || c.type === "bool" ? (
                <div className="field">
                  <select
                    id={`f-${c.field}`}
                    className="field__input"
                    value={values[c.field] ?? ""}
                    onChange={(e) => set(c.field, e.target.value)}
                  >
                    <option value="">any</option>
                    {c.type === "bool"
                      ? [["true", "yes"], ["false", "no"]].map(([v, l]) => (
                          <option key={v} value={v}>{l}</option>
                        ))
                      : c.options?.map((o) => (
                          <option key={o} value={o}>{o.replace(/_/g, " ")}</option>
                        ))}
                  </select>
                </div>
              ) : null}

              {c.type === "int_range" || c.type === "float_range" ? (
                <div className="row gap-1">
                  <div className="field" style={{ flex: 1 }}>
                    <input
                      className="field__input" type="number" placeholder="min"
                      step={c.type === "int_range" ? 1 : "any"} min={c.min} max={c.max}
                      value={values[`${c.field}_gte`] ?? ""}
                      onChange={(e) => set(`${c.field}_gte`, e.target.value)}
                      aria-label={`${c.label} minimum`}
                    />
                  </div>
                  <div className="field" style={{ flex: 1 }}>
                    <input
                      className="field__input" type="number" placeholder="max"
                      step={c.type === "int_range" ? 1 : "any"} min={c.min} max={c.max}
                      value={values[`${c.field}_lte`] ?? ""}
                      onChange={(e) => set(`${c.field}_lte`, e.target.value)}
                      aria-label={`${c.label} maximum`}
                    />
                  </div>
                </div>
              ) : null}

              {c.type === "float_min" || c.type === "float_max" ? (
                <div className="field">
                  <input
                    id={`f-${c.field}`}
                    className="field__input" type="number" step="any"
                    placeholder={c.type === "float_min" ? "≥" : "≤"}
                    value={values[`${c.field}_${c.type === "float_min" ? "gte" : "lte"}`] ?? ""}
                    onChange={(e) =>
                      set(`${c.field}_${c.type === "float_min" ? "gte" : "lte"}`, e.target.value)
                    }
                  />
                </div>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
