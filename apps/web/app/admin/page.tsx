"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { money, relTime } from "../../lib/format";

/* Admin — everything that configures the desk.

   The mockup had no admin surface, so this is designed as though it always
   belonged to Harmony OS: a tab strip of sections, cards that state what a
   setting DOES rather than only naming it, and secrets shown as last-four
   only. Nothing here invents a control the API cannot honour. */

const SECTIONS = [
  "Integrations", "Flags", "Branding", "Engine",
  "Users", "Templates", "Health", "Audit",
] as const;
type Section = (typeof SECTIONS)[number];

const LEVEL: Record<string, { tone: string; label: string }> = {
  required: { tone: "loss", label: "Required" },
  conditional: { tone: "warn", label: "Conditional" },
  optional: { tone: "neutral", label: "Optional" },
};

function Note({ ok, children }: { ok: boolean | null; children: React.ReactNode }) {
  if (ok === null) return null;
  return (
    <p className="t-sm mt-3">
      <span className={`pill pill--${ok ? "gain" : "loss"}`}>{ok ? "Saved" : "Failed"}</span>{" "}
      <span className="muted">{children}</span>
    </p>
  );
}

/* ---------------------------------------------------------------- */

type Integration = {
  slug: string; name: string; category: string; env_var: string | null;
  required_level: string; condition: string | null; signup_url: string | null;
  purpose: string; consumers: string[]; test: string | null;
  hot_reload: boolean; reload_note: string | null;
  configured: boolean; source: string | null; value_last4: string | null;
  verified_at: string | null; verify_error: string | null;
};

function Integrations() {
  const [items, setItems] = useState<Integration[] | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<Record<string, string>>({});

  const load = useCallback(() => {
    authFetch("/v1/admin/integrations")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setItems(d.items ?? []))
      .catch(() => setItems([]));
  }, []);
  useEffect(() => { load(); }, [load]);

  async function save(slug: string) {
    const value = (draft[slug] ?? "").trim();
    if (!value) return;
    setBusy(slug);
    const res = await authFetch(`/v1/admin/integrations/${slug}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    });
    setMsg((m) => ({ ...m, [slug]: res.ok ? "Stored and live." : "Could not store that." }));
    setDraft((d) => ({ ...d, [slug]: "" }));
    setBusy(null);
    load();
  }

  async function verify(slug: string) {
    setBusy(slug);
    const res = await authFetch(`/v1/admin/integrations/${slug}/test`, { method: "POST" });
    const body = await res.json().catch(() => ({}));
    setMsg((m) => ({
      ...m,
      [slug]: body.ok ? "Verified against the vendor." : (body.error ?? "Verification failed."),
    }));
    setBusy(null);
    load();
  }

  async function generate(slug: string) {
    setBusy(slug);
    const res = await authFetch(`/v1/admin/integrations/${slug}/generate`, { method: "POST" });
    setMsg((m) => ({ ...m, [slug]: res.ok ? "Generated." : "Could not generate." }));
    setBusy(null);
    load();
  }

  async function clear(slug: string) {
    if (!window.confirm(`Remove the stored ${slug} value?`)) return;
    setBusy(slug);
    await authFetch(`/v1/admin/integrations/${slug}`, { method: "DELETE" });
    setBusy(null);
    load();
  }

  if (!items) return <p className="dim">Loading the registry…</p>;

  const groups = [...new Set(items.map((i) => i.category))];

  return (
    <>
      <p className="t-sm muted">
        Every external credential the desk uses, and which agent consumes it.
        Values are encrypted at rest; a stored value overrides the environment.
      </p>

      {groups.map((cat) => (
        <section className="card mt-4" key={cat} aria-label={cat}>
          <div className="card__head">
            <h3 className="card__title">{cat}</h3>
          </div>

          <div className="col gap-4">
            {items.filter((i) => i.category === cat).map((i) => (
              <div key={i.slug} className="card card--inset" style={{ padding: "var(--sp-4)" }}>
                <div className="row row--between row--wrap gap-2">
                  <div style={{ minWidth: 0 }}>
                    <p className="w-600">{i.name}</p>
                    <p className="t-2xs dim mono">{i.env_var ?? i.slug}</p>
                  </div>
                  <div className="row gap-2 row--wrap">
                    <span className={`pill pill--${LEVEL[i.required_level]?.tone ?? "neutral"}`}>
                      {LEVEL[i.required_level]?.label ?? i.required_level}
                    </span>
                    {i.configured ? (
                      <span className="pill pill--gain">Set ····{i.value_last4 ?? ""}</span>
                    ) : (
                      <span className="pill pill--outline">Not set</span>
                    )}
                    {i.verified_at ? <span className="pill pill--gain">Verified</span> : null}
                  </div>
                </div>

                <p className="t-sm muted mt-2">{i.purpose}</p>
                {i.condition ? (
                  <p className="t-2xs dim mt-1">Needed when: {i.condition}</p>
                ) : null}

                <div className="row row--wrap gap-1 mt-2">
                  {i.consumers.map((c) => (
                    <span className="pill pill--neutral" key={c}>{c}</span>
                  ))}
                </div>

                <div className="row gap-2 row--wrap mt-3">
                  <div className="field" style={{ flex: "1 1 14rem" }}>
                    <input
                      className="field__input"
                      type="password"
                      autoComplete="off"
                      placeholder={i.configured ? "Replace the stored value…" : "Paste the value…"}
                      value={draft[i.slug] ?? ""}
                      onChange={(e) => setDraft((d) => ({ ...d, [i.slug]: e.target.value }))}
                      aria-label={`${i.name} value`}
                    />
                  </div>
                  <button
                    type="button"
                    className="btn btn--primary btn--sm"
                    onClick={() => save(i.slug)}
                    disabled={busy === i.slug || !(draft[i.slug] ?? "").trim()}
                  >
                    Save
                  </button>
                  {i.test ? (
                    <button
                      type="button" className="btn btn--secondary btn--sm"
                      onClick={() => verify(i.slug)} disabled={busy === i.slug || !i.configured}
                    >
                      Verify
                    </button>
                  ) : null}
                  {!i.test && !i.env_var ? (
                    <button
                      type="button" className="btn btn--secondary btn--sm"
                      onClick={() => generate(i.slug)} disabled={busy === i.slug}
                    >
                      Generate
                    </button>
                  ) : null}
                  {i.configured ? (
                    <button
                      type="button" className="btn btn--ghost btn--sm"
                      onClick={() => clear(i.slug)} disabled={busy === i.slug}
                    >
                      Clear
                    </button>
                  ) : null}
                  {i.signup_url ? (
                    <a
                      className="btn btn--ghost btn--sm" href={i.signup_url}
                      target="_blank" rel="noopener noreferrer"
                    >
                      Get a key ↗
                    </a>
                  ) : null}
                </div>

                {!i.hot_reload && i.reload_note ? (
                  <p className="t-2xs dim mt-2">{i.reload_note}</p>
                ) : null}
                {i.verify_error ? (
                  <p className="t-2xs mt-2" style={{ color: "var(--loss-text)" }}>
                    {i.verify_error}
                  </p>
                ) : null}
                {msg[i.slug] ? <p className="t-2xs dim mt-2">{msg[i.slug]}</p> : null}
              </div>
            ))}
          </div>
        </section>
      ))}
    </>
  );
}

/* ---------------------------------------------------------------- */

const FLAG_LABELS: Record<string, string> = {
  markets: "Market overview page — retired in favour of the Terminal",
};

function Flags() {
  const [flags, setFlags] = useState<Record<string, boolean> | null>(null);
  const [ok, setOk] = useState<boolean | null>(null);

  useEffect(() => {
    authFetch("/v1/admin/flags")
      .then((r) => (r.ok ? r.json() : { flags: {} }))
      .then((d) => setFlags(d.flags ?? {}))
      .catch(() => setFlags({}));
  }, []);

  async function toggle(flag: string, enabled: boolean) {
    const res = await authFetch("/v1/admin/flags", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ flag, enabled }),
    });
    setOk(res.ok);
    if (res.ok) setFlags((s) => ({ ...(s ?? {}), [flag]: enabled }));
  }

  if (!flags) return <p className="dim">Loading…</p>;

  return (
    <section className="card">
      <div className="card__head">
        <h3 className="card__title">Feature flags</h3>
        <span className="t-2xs dim">applied immediately, no deploy</span>
      </div>
      <div className="col gap-3">
        {Object.entries(flags).map(([k, v]) => (
          <label className="row gap-3 row--between" key={k} style={{ cursor: "pointer" }}>
            <span className="col" style={{ minWidth: 0 }}>
              <span className="w-600 mono">{k}</span>
              <span className="t-2xs dim">{FLAG_LABELS[k] ?? "Runtime feature flag"}</span>
            </span>
            <input
              type="checkbox"
              checked={v}
              onChange={(e) => toggle(k, e.target.checked)}
              aria-label={`Enable ${k}`}
            />
          </label>
        ))}
      </div>
      <Note ok={ok}>Flag applied.</Note>
    </section>
  );
}

/* ---------------------------------------------------------------- */

function Branding() {
  const [brand, setBrand] = useState("");
  const [retention, setRetention] = useState<string>("");
  const [ok, setOk] = useState<boolean | null>(null);

  useEffect(() => {
    authFetch("/v1/admin/branding")
      .then((r) => (r.ok ? r.json() : null))
      .then((b) => {
        if (!b) return;
        setBrand(b.brand_name ?? "");
        setRetention(b.retention_days == null ? "" : String(b.retention_days));
      })
      .catch(() => {});
  }, []);

  async function save() {
    const res = await authFetch("/v1/admin/branding", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        brand_name: brand,
        retention_days: retention === "" ? null : Number(retention),
      }),
    });
    setOk(res.ok);
  }

  return (
    <section className="card">
      <div className="card__head">
        <h3 className="card__title">Branding &amp; retention</h3>
      </div>
      <div className="grid g-2 gap-4">
        <div className="col gap-2">
          <label className="label" htmlFor="brand">Brand name</label>
          <div className="field">
            <input
              id="brand" className="field__input" value={brand}
              onChange={(e) => setBrand(e.target.value)} maxLength={80}
            />
          </div>
          <p className="t-2xs dim">Shown in the rail, the page title and every email.</p>
        </div>
        <div className="col gap-2">
          <label className="label" htmlFor="ret">Data retention (days)</label>
          <div className="field">
            <input
              id="ret" className="field__input" type="number" min={7} max={3650}
              value={retention} placeholder="keep everything"
              onChange={(e) => setRetention(e.target.value)}
            />
          </div>
          <p className="t-2xs dim">
            Analysis events and notifications older than this are purged nightly.
          </p>
        </div>
      </div>
      <button type="button" className="btn btn--primary btn--sm mt-4" onClick={save}>
        Save
      </button>
      <Note ok={ok}>Branding updated.</Note>
    </section>
  );
}

/* ---------------------------------------------------------------- */

type LlmCfg = {
  llm_provider: string; deep_think_llm: string; quick_think_llm: string;
  max_debate_rounds: number; monthly_spend_cap_usd: number | null;
  providers: string[];
};

function Engine() {
  const [cfg, setCfg] = useState<LlmCfg | null>(null);
  const [ok, setOk] = useState<boolean | null>(null);

  useEffect(() => {
    authFetch("/v1/admin/llm-config")
      .then((r) => (r.ok ? r.json() : null))
      .then(setCfg)
      .catch(() => {});
  }, []);

  async function save() {
    if (!cfg) return;
    const res = await authFetch("/v1/admin/llm-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        llm_provider: cfg.llm_provider,
        deep_think_llm: cfg.deep_think_llm,
        quick_think_llm: cfg.quick_think_llm,
        max_debate_rounds: cfg.max_debate_rounds,
        monthly_spend_cap_usd: cfg.monthly_spend_cap_usd,
      }),
    });
    setOk(res.ok);
  }

  if (!cfg) return <p className="dim">Loading…</p>;
  const set = (patch: Partial<LlmCfg>) => setCfg({ ...cfg, ...patch });

  return (
    <section className="card">
      <div className="card__head">
        <h3 className="card__title">Engine</h3>
        <span className="t-2xs dim">which models argue, and how hard</span>
      </div>

      <div className="grid g-2 gap-4">
        <div className="col gap-2">
          <label className="label" htmlFor="prov">Provider</label>
          <div className="field">
            <select
              id="prov" className="field__input" value={cfg.llm_provider}
              onChange={(e) => set({ llm_provider: e.target.value })}
            >
              {(cfg.providers ?? [cfg.llm_provider]).map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="col gap-2">
          <label className="label" htmlFor="rounds">Debate rounds</label>
          <div className="field">
            <input
              id="rounds" className="field__input" type="number" min={1} max={3}
              value={cfg.max_debate_rounds}
              onChange={(e) => set({ max_debate_rounds: Number(e.target.value) })}
            />
          </div>
          <p className="t-2xs dim">More rounds cost more and take longer.</p>
        </div>
        <div className="col gap-2">
          <label className="label" htmlFor="deep">Deep-think model</label>
          <div className="field">
            <input
              id="deep" className="field__input mono" value={cfg.deep_think_llm}
              onChange={(e) => set({ deep_think_llm: e.target.value })}
            />
          </div>
        </div>
        <div className="col gap-2">
          <label className="label" htmlFor="quick">Quick-think model</label>
          <div className="field">
            <input
              id="quick" className="field__input mono" value={cfg.quick_think_llm}
              onChange={(e) => set({ quick_think_llm: e.target.value })}
            />
          </div>
        </div>
        <div className="col gap-2">
          <label className="label" htmlFor="cap">Monthly spend cap (USD)</label>
          <div className="field">
            <input
              id="cap" className="field__input" type="number" min={0}
              value={cfg.monthly_spend_cap_usd ?? ""}
              placeholder="uncapped"
              onChange={(e) =>
                set({ monthly_spend_cap_usd: e.target.value === "" ? null : Number(e.target.value) })
              }
            />
          </div>
          <p className="t-2xs dim">Runs are refused once the cap is reached.</p>
        </div>
      </div>

      <button type="button" className="btn btn--primary btn--sm mt-4" onClick={save}>
        Save
      </button>
      <Note ok={ok}>Engine configuration updated.</Note>
    </section>
  );
}

/* ---------------------------------------------------------------- */

type User = {
  user_id: string; email: string; display_name: string | null;
  role: string; is_active: boolean; created_at: string;
};

function Users() {
  const [users, setUsers] = useState<User[] | null>(null);
  const [ok, setOk] = useState<boolean | null>(null);

  const load = useCallback(() => {
    authFetch("/v1/admin/users")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setUsers(d.items ?? []))
      .catch(() => setUsers([]));
  }, []);
  useEffect(() => { load(); }, [load]);

  async function setRole(id: string, role: string) {
    const res = await authFetch(`/v1/admin/users/${id}/role`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role }),
    });
    setOk(res.ok);
    load();
  }

  if (!users) return <p className="dim">Loading…</p>;

  return (
    <section className="card card--flush">
      <div className="card__head">
        <h3 className="card__title">Members</h3>
        <span className="t-2xs dim">{users.length}</span>
      </div>
      <div className="table-wrap table-wrap--scroll">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Member</th>
              <th scope="col">Role</th>
              <th scope="col">State</th>
              <th scope="col" className="tr">Joined</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.user_id}>
                <td>
                  <span className="table__sym">{u.display_name || u.email}</span>{" "}
                  <span className="table__sub">{u.email}</span>
                </td>
                <td>
                  <select
                    className="field__input"
                    value={u.role}
                    onChange={(e) => setRole(u.user_id, e.target.value)}
                    aria-label={`Role for ${u.email}`}
                    style={{ padding: "2px 6px" }}
                  >
                    {["member", "admin", "super_admin"].map((r) => (
                      <option key={r} value={r}>{r}</option>
                    ))}
                  </select>
                </td>
                <td>
                  <span className={`pill pill--${u.is_active ? "gain" : "neutral"}`}>
                    {u.is_active ? "Active" : "Disabled"}
                  </span>
                </td>
                <td className="num tr">{relTime(u.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Note ok={ok}>Role updated.</Note>
    </section>
  );
}

/* ---------------------------------------------------------------- */

function Templates() {
  const [items, setItems] = useState<
    { notif_type: string; title_tmpl: string; body_tmpl: string }[] | null
  >(null);

  useEffect(() => {
    authFetch("/v1/admin/templates")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setItems(d.items ?? []))
      .catch(() => setItems([]));
  }, []);

  if (!items) return <p className="dim">Loading…</p>;

  return (
    <section className="card">
      <div className="card__head">
        <h3 className="card__title">Notification copy</h3>
        <span className="t-2xs dim">tenant overrides; absent means platform default</span>
      </div>
      {items.length ? (
        <dl className="dl">
          {items.map((t) => (
            <div className="dl__row" key={t.notif_type}>
              <dt className="mono">{t.notif_type}</dt>
              <dd className="truncate">{t.title_tmpl}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <div className="empty">
          <p className="empty__title">No overrides</p>
          <p className="empty__body">
            Every notification uses the platform default wording.
          </p>
        </div>
      )}
    </section>
  );
}

/* ---------------------------------------------------------------- */

function Health() {
  const [usage, setUsage] = useState<
    { per_day: { day: string; runs: number }[]; by_status: Record<string, number>; cost_usd_30d: number } | null
  >(null);
  const [services, setServices] = useState<
    Record<string, { healthy: boolean; latency_ms: number | null }> | null
  >(null);
  const [vstats, setVstats] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    authFetch("/v1/admin/usage").then((r) => (r.ok ? r.json() : null)).then(setUsage).catch(() => {});
    authFetch("/v1/admin/services").then((r) => (r.ok ? r.json() : null)).then(setServices).catch(() => {});
    authFetch("/v1/admin/validation-stats").then((r) => (r.ok ? r.json() : null)).then(setVstats).catch(() => {});
  }, []);

  return (
    <>
      <section className="grid g-12">
        <div className="card col-4">
          <p className="label">Spend · 30 days</p>
          <p className="stat__value stat__value--hero">
            {usage ? money(usage.cost_usd_30d) : "—"}
          </p>
          <p className="t-2xs dim mt-2">across every analysis and validation</p>
        </div>

        <div className="card col-4">
          <p className="label">Runs by outcome</p>
          <div className="col gap-2 mt-3">
            {usage
              ? Object.entries(usage.by_status).map(([k, v]) => (
                  <div className="row row--between" key={k}>
                    <span className="t-sm">{k}</span>
                    <span className="mono w-600">{v}</span>
                  </div>
                ))
              : <span className="dim">—</span>}
          </div>
        </div>

        <div className="card col-4">
          <p className="label">Services</p>
          <div className="col gap-2 mt-3">
            {services
              ? Object.entries(services).map(([name, s]) => (
                  <div className="row row--between" key={name}>
                    <span className="t-sm mono">{name}</span>
                    <span className={`pill pill--${s.healthy ? "gain" : "loss"}`}>
                      {s.healthy ? `${s.latency_ms ?? "?"}ms` : "down"}
                    </span>
                  </div>
                ))
              : <span className="dim">—</span>}
          </div>
        </div>
      </section>

      {vstats ? (
        <section className="card mt-4">
          <div className="card__head">
            <h3 className="card__title">Quant desk</h3>
            <span className="t-2xs dim">
              {String(vstats.total ?? 0)} validations · quota {String(vstats.quota_per_day ?? "—")}/day
            </span>
          </div>
          <dl className="dl">
            <div className="dl__row">
              <dt>Failure rate</dt>
              <dd className="num">
                {vstats.failure_rate != null
                  ? `${(Number(vstats.failure_rate) * 100).toFixed(1)}%` : "—"}
              </dd>
            </div>
            <div className="dl__row">
              <dt>Cache hit rate</dt>
              <dd className="num">
                {vstats.cache_hit_rate != null
                  ? `${(Number(vstats.cache_hit_rate) * 100).toFixed(1)}%` : "—"}
              </dd>
            </div>
            <div className="dl__row">
              <dt>Average duration</dt>
              <dd className="num">
                {vstats.avg_duration_seconds != null
                  ? `${Math.round(Number(vstats.avg_duration_seconds))}s` : "—"}
              </dd>
            </div>
          </dl>
          {Number(vstats.failure_rate ?? 0) > 0.5 ? (
            <p className="t-sm mt-3">
              <span className="pill pill--warn">Attention</span>{" "}
              <span className="muted">
                Most validations are failing — usually a missing LLM key for the
                sidecar. Check Integrations.
              </span>
            </p>
          ) : null}
        </section>
      ) : null}
    </>
  );
}

/* ---------------------------------------------------------------- */

function Audit() {
  const [items, setItems] = useState<
    { id: number; action: string; target: Record<string, unknown>; created_at: string }[] | null
  >(null);

  useEffect(() => {
    authFetch("/v1/admin/audit-log")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setItems(d.items ?? []))
      .catch(() => setItems([]));
  }, []);

  if (!items) return <p className="dim">Loading…</p>;

  return (
    <section className="card card--flush">
      <div className="card__head">
        <h3 className="card__title">Audit log</h3>
        <span className="t-2xs dim">insert-only</span>
      </div>
      {items.length ? (
        <div className="table-wrap table-wrap--scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Action</th>
                <th scope="col">Target</th>
                <th scope="col" className="tr">When</th>
              </tr>
            </thead>
            <tbody>
              {items.map((a) => (
                <tr key={a.id}>
                  <td className="table__sym">{a.action}</td>
                  <td className="t-xs dim truncate" style={{ maxWidth: "22rem" }}>
                    {JSON.stringify(a.target)}
                  </td>
                  <td className="num tr">{relTime(a.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty" style={{ padding: "var(--sp-8)" }}>
          <p className="empty__body">Nothing recorded yet.</p>
        </div>
      )}
    </section>
  );
}

/* ---------------------------------------------------------------- */

export default function AdminPage() {
  const router = useRouter();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [section, setSection] = useState<Section>("Integrations");

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    authFetch("/v1/auth/me")
      .then((r) => r.json())
      .then((me) => setAllowed(["admin", "super_admin"].includes(me.role)))
      .catch(() => setAllowed(false));
  }, [router]);

  if (allowed === null) return <p className="dim">Loading…</p>;
  if (!allowed) {
    return (
      <section className="card">
        <div className="empty">
          <p className="empty__title">Admin only</p>
          <p className="empty__body">
            This surface configures the desk for everyone in the workspace.
          </p>
        </div>
      </section>
    );
  }

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Operate</p>
          <h1 className="page-head__title mt-1">Admin</h1>
          <p className="page-head__sub">
            Keys, models, members and the record of what changed.
          </p>
        </div>
      </div>

      <div className="tabs" role="tablist" aria-label="Admin sections">
        {SECTIONS.map((s) => (
          <button
            key={s}
            type="button"
            role="tab"
            className="tabs__tab"
            aria-selected={section === s}
            onClick={() => setSection(s)}
          >
            {s}
          </button>
        ))}
      </div>

      {section === "Integrations" ? <Integrations /> : null}
      {section === "Flags" ? <Flags /> : null}
      {section === "Branding" ? <Branding /> : null}
      {section === "Engine" ? <Engine /> : null}
      {section === "Users" ? <Users /> : null}
      {section === "Templates" ? <Templates /> : null}
      {section === "Health" ? <Health /> : null}
      {section === "Audit" ? <Audit /> : null}
    </>
  );
}
