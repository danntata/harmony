"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";

const TABS = ["Integrations", "Branding", "Users", "Engine", "Keys", "Templates", "Usage", "Audit"] as const;
type Tab = (typeof TABS)[number];

function Section({ children }: { children: React.ReactNode }) {
  return <section className="glass flex flex-col gap-3 p-5">{children}</section>;
}

const inputCls = "glass px-3 py-1.5 text-sm outline-none";
const btnCls = "rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50";
const btnStyle = { background: "var(--steel)", color: "var(--ground)" } as const;

export default function AdminPage() {
  const router = useRouter();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [tab, setTab] = useState<Tab>("Integrations");
  const [flash, setFlash] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    authFetch("/v1/auth/me")
      .then((r) => r.json())
      .then((me) => setAllowed(["admin", "super_admin"].includes(me.role)))
      .catch(() => setAllowed(false));
  }, [router]);

  function saved(msg = "Saved") {
    setFlash(msg);
    setTimeout(() => setFlash(null), 2000);
  }

  if (allowed === null) return <p style={{ color: "var(--ink-3)" }}>Checking access…</p>;
  if (!allowed)
    return (
      <div className="glass p-8">
        <h1 className="font-display text-xl mb-1">Admin access required</h1>
        <p className="text-sm" style={{ color: "var(--ink-2)" }}>
          Your account doesn't have the admin role for this workspace.
        </p>
      </div>
    );

  return (
    <div className="flex flex-col gap-4">
      <div className="glass flex flex-wrap items-center gap-1 px-3 py-2">
        <h1 className="font-display mr-3 text-xl">Admin</h1>
        {TABS.map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className="rounded-lg px-3 py-1 text-sm"
            style={
              tab === t
                ? { background: "var(--steel)", color: "var(--ground)", fontWeight: 600 }
                : { color: "var(--ink-2)" }
            }
          >
            {t}
          </button>
        ))}
        {flash && <span className="ml-auto text-xs" style={{ color: "var(--gain)" }}>{flash} ✓</span>}
      </div>
      {tab === "Integrations" && <IntegrationsTab onSaved={saved} />}
      {tab === "Branding" && <BrandingTab onSaved={saved} />}
      {tab === "Users" && <UsersTab onSaved={saved} />}
      {tab === "Engine" && <EngineTab onSaved={saved} />}
      {tab === "Keys" && <KeysTab onSaved={saved} />}
      {tab === "Templates" && <TemplatesTab onSaved={saved} />}
      {tab === "Usage" && <UsageTab />}
      {tab === "Audit" && <AuditTab />}
    </div>
  );
}

// ── Integrations (PS-A: every external key, one checklist) ────────────

type IntegrationCard = {
  slug: string; name: string; category: string; env_var: string | null;
  required_level: "required" | "conditional" | "optional"; condition?: string;
  signup_url?: string | null; pointer?: string; purpose: string;
  consumers: string[]; test?: string | null; generate?: boolean;
  hot_reload?: boolean; reload_note?: string; rate_limit_note?: string;
  configured: boolean; source: "registry" | "env" | null;
  value_last4: string | null; verified_at: string | null;
  verify_error: string | null;
};

const LEVEL_STYLE: Record<string, { color: string; label: string }> = {
  required: { color: "var(--loss)", label: "REQUIRED" },
  conditional: { color: "var(--gold)", label: "CONDITIONAL" },
  optional: { color: "var(--ink-3)", label: "OPTIONAL" },
};

function IntegrationsTab({ onSaved }: { onSaved: () => void }) {
  const [items, setItems] = useState<IntegrationCard[]>([]);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [testing, setTesting] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<Record<string, string>>({});
  const [generated, setGenerated] = useState<Record<string, string>>({});

  const load = useCallback(() => {
    authFetch("/v1/admin/integrations").then((r) => r.json())
      .then((d) => setItems(d.items ?? [])).catch(() => {});
  }, []);
  useEffect(load, [load]);

  async function save(slug: string) {
    const value = inputs[slug];
    if (!value) return;
    const res = await authFetch(`/v1/admin/integrations/${slug}`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    });
    if (res.ok) {
      const b = await res.json();
      setInputs((s) => ({ ...s, [slug]: "" }));
      onSaved();
      if (!b.hot_reload && b.reload_note) {
        setTestResult((s) => ({ ...s, [slug]: `saved — ${b.reload_note}` }));
      }
      load();
    }
  }

  async function clear(slug: string) {
    await authFetch(`/v1/admin/integrations/${slug}`, { method: "DELETE" });
    load();
  }

  async function runTest(slug: string) {
    setTesting(slug);
    const res = await authFetch(`/v1/admin/integrations/${slug}/test`, { method: "POST" });
    const b = await res.json();
    setTesting(null);
    setTestResult((s) => ({
      ...s,
      [slug]: res.ok ? (b.ok ? "✓ verified" : `✗ ${b.error}`) : `✗ ${b.detail}`,
    }));
    load();
  }

  async function generate(slug: string) {
    const res = await authFetch(`/v1/admin/integrations/${slug}/generate`, { method: "POST" });
    const b = await res.json();
    setGenerated((s) => ({
      ...s,
      [slug]: res.ok
        ? (b.token ? `${b.token}\n${b.note}` : `public: ${b.public_key}\nprivate: ${b.private_key}\n${b.note}`)
        : `✗ ${b.detail}`,
    }));
  }

  const categories = [...new Set(items.map((i) => i.category))];
  const required = items.filter((i) => i.required_level === "required");
  const readyCount = required.filter((i) => i.configured).length;

  return (
    <Section>
      <div className="flex items-center gap-3">
        <h2 className="font-display text-lg font-semibold">Integrations</h2>
        <span className="rounded-full px-2.5 py-0.5 font-mono text-xs"
          style={readyCount === required.length
            ? { color: "var(--gain)", background: "color-mix(in srgb, var(--gain) 12%, transparent)" }
            : { color: "var(--gold)", background: "color-mix(in srgb, var(--gold) 14%, transparent)" }}>
          {readyCount}/{required.length} required configured
        </span>
      </div>
      <p className="text-xs" style={{ color: "var(--ink-3)" }}>
        Every external key the platform consumes, mapped to what uses it. Work
        top to bottom: sign up, paste, save, test. Registry values override
        <code> .env</code> and hot-reload where marked.
      </p>
      {categories.map((cat) => (
        <div key={cat} className="flex flex-col gap-2">
          <h3 className="mt-2 text-sm font-semibold">{cat}</h3>
          {items.filter((i) => i.category === cat).map((i) => {
            const lvl = LEVEL_STYLE[i.required_level];
            return (
              <div key={i.slug} className="flex flex-col gap-1.5 rounded-xl p-3"
                   style={{ background: "color-mix(in srgb, var(--steel) 6%, transparent)" }}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold">{i.name}</span>
                  <span className="rounded-full px-2 py-0.5 text-[9px] font-bold tracking-wider"
                        style={{ color: lvl.color, background: `color-mix(in srgb, ${lvl.color} 12%, transparent)` }}
                        title={i.condition}>
                    {lvl.label}{i.condition ? " *" : ""}
                  </span>
                  {i.configured ? (
                    <span className="font-mono text-[10px]" style={{ color: "var(--gain)" }}>
                      ● {i.source === "registry" ? `saved ····${i.value_last4}` : "from .env"}
                      {i.verified_at ? " · verified" : ""}
                    </span>
                  ) : (
                    <span className="font-mono text-[10px]" style={{ color: "var(--ink-3)" }}>○ not set</span>
                  )}
                  <span className="ml-auto flex gap-2 text-[11px]">
                    {i.signup_url && (
                      <a href={i.signup_url} target="_blank" rel="noopener noreferrer"
                         className="underline" style={{ color: "var(--steel)" }}>get a key ↗</a>
                    )}
                    {i.pointer && <span style={{ color: "var(--ink-3)" }}>managed in {i.pointer}</span>}
                  </span>
                </div>
                <p className="text-xs" style={{ color: "var(--ink-2)" }}>{i.purpose}</p>
                <div className="flex flex-wrap gap-1">
                  {i.consumers.map((c) => (
                    <span key={c} className="rounded-full px-2 py-0.5 text-[9px] font-mono"
                          style={{ background: "color-mix(in srgb, var(--steel) 12%, transparent)", color: "var(--ink-2)" }}>
                      {c}
                    </span>
                  ))}
                </div>
                {i.rate_limit_note && (
                  <span className="text-[10px]" style={{ color: "var(--gold)" }}>⚠ {i.rate_limit_note}</span>
                )}
                {!i.pointer && (
                  <div className="flex flex-wrap items-center gap-2">
                    {!i.generate && (
                      <input
                        type="password" value={inputs[i.slug] ?? ""}
                        onChange={(e) => setInputs((s) => ({ ...s, [i.slug]: e.target.value }))}
                        placeholder={i.env_var ? `${i.env_var} value` : "value"}
                        className={inputCls + " flex-1 min-w-[180px]"} autoComplete="off"
                      />
                    )}
                    {!i.generate && (
                      <button type="button" onClick={() => save(i.slug)}
                              disabled={!inputs[i.slug]} className={btnCls} style={btnStyle}>
                        Save
                      </button>
                    )}
                    {i.generate && (
                      <button type="button" onClick={() => generate(i.slug)}
                              className={btnCls} style={btnStyle}>
                        Generate
                      </button>
                    )}
                    {i.test && i.configured && (
                      <button type="button" onClick={() => runTest(i.slug)}
                              disabled={testing === i.slug}
                              className={btnCls}
                              style={{ background: "color-mix(in srgb, var(--gold) 20%, transparent)", color: "var(--ink-1)" }}>
                        {testing === i.slug ? "Testing…" : "Test"}
                      </button>
                    )}
                    {i.source === "registry" && (
                      <button type="button" onClick={() => clear(i.slug)}
                              className="text-xs underline" style={{ color: "var(--loss)" }}>
                        clear
                      </button>
                    )}
                  </div>
                )}
                {testResult[i.slug] && (
                  <span className="font-mono text-[11px]"
                        style={{ color: testResult[i.slug].startsWith("✓") ? "var(--gain)"
                                 : testResult[i.slug].startsWith("saved") ? "var(--gold)" : "var(--loss)" }}>
                    {testResult[i.slug]}
                  </span>
                )}
                {i.verify_error && !testResult[i.slug] && (
                  <span className="font-mono text-[11px]" style={{ color: "var(--loss)" }}>
                    last test: ✗ {i.verify_error}
                  </span>
                )}
                {generated[i.slug] && (
                  <pre className="overflow-x-auto rounded-lg p-2 text-[10px]"
                       style={{ background: "color-mix(in srgb, var(--steel) 10%, transparent)" }}>
                    {generated[i.slug]}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      ))}
    </Section>
  );
}

// ── Branding ──────────────────────────────────────────────────────────

const FLAG_LABELS: Record<string, string> = {
  markets: "Markets overview page (retired to the Terminal by default)",
};

function FeatureFlags() {
  const [flags, setFlags] = useState<Record<string, boolean> | null>(null);
  useEffect(() => {
    authFetch("/v1/admin/flags").then((r) => r.json())
      .then((d) => setFlags(d.flags)).catch(() => {});
  }, []);
  async function toggle(flag: string, enabled: boolean) {
    await authFetch("/v1/admin/flags", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ flag, enabled }),
    });
    setFlags((s) => ({ ...(s ?? {}), [flag]: enabled }));
  }
  if (!flags) return null;
  return (
    <div className="mt-4 flex flex-col gap-2 border-t pt-3" style={{ borderColor: "var(--border)" }}>
      <h3 className="text-sm font-semibold">Surfaces</h3>
      <p className="text-[11px]" style={{ color: "var(--ink-3)" }}>
        Retired surfaces are hidden but not deleted — flip a flag to restore one
        instantly (reload the app to see the nav change).
      </p>
      {Object.entries(flags).map(([flag, enabled]) => (
        <label key={flag} className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={enabled}
                 onChange={(e) => toggle(flag, e.target.checked)} />
          <span>{FLAG_LABELS[flag] ?? flag}</span>
          <span className="font-mono text-[10px]" style={{ color: enabled ? "var(--gain)" : "var(--ink-3)" }}>
            {enabled ? "enabled" : "retired"}
          </span>
        </label>
      ))}
    </div>
  );
}

function BrandingTab({ onSaved }: { onSaved: () => void }) {
  const [brand, setBrand] = useState("");
  const [steel, setSteel] = useState("#4a6b8a");
  const [gold, setGold] = useState("#b08a3e");

  useEffect(() => {
    authFetch("/v1/admin/branding").then((r) => r.json()).then((b) => {
      setBrand(b.brand_name);
      setSteel(b.theme_tokens["--steel"] ?? "#4a6b8a");
      setGold(b.theme_tokens["--gold"] ?? "#b08a3e");
    });
  }, []);

  // Live preview: paint the whole app shell before saving.
  useEffect(() => {
    document.documentElement.style.setProperty("--steel", steel);
    document.documentElement.style.setProperty("--gold", gold);
    return () => {
      document.documentElement.style.removeProperty("--steel");
      document.documentElement.style.removeProperty("--gold");
    };
  }, [steel, gold]);

  async function save() {
    await authFetch("/v1/admin/branding", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        brand_name: brand,
        theme_tokens: { "--steel": steel, "--gold": gold },
      }),
    });
    onSaved();
  }

  return (
    <Section>
      <h2 className="font-display text-lg font-semibold">Branding</h2>
      <p className="text-xs" style={{ color: "var(--ink-3)" }}>
        Changes preview live on this page; Save applies them to every user on
        next page load — no redeploy.
      </p>
      <label className="flex items-center gap-3 text-sm">
        Brand name
        <input value={brand} onChange={(e) => setBrand(e.target.value)} className={`${inputCls} w-64`} />
      </label>
      <label className="flex items-center gap-3 text-sm">
        Primary (steel)
        <input type="color" value={steel} onChange={(e) => setSteel(e.target.value)} aria-label="Primary color" />
        <span className="font-mono text-xs">{steel}</span>
      </label>
      <label className="flex items-center gap-3 text-sm">
        Accent (gold)
        <input type="color" value={gold} onChange={(e) => setGold(e.target.value)} aria-label="Accent color" />
        <span className="font-mono text-xs">{gold}</span>
      </label>
      <div className="glass flex items-center gap-4 p-4" style={{ borderColor: "var(--gold)" }}>
        <span className="font-display text-lg">{brand || "Brand"}</span>
        <span style={{ color: "var(--gold)" }}>★★★★☆</span>
        <button type="button" className={btnCls} style={btnStyle}>Sample button</button>
      </div>
      <button type="button" onClick={save} className={`${btnCls} self-start`} style={btnStyle}>
        Save branding
      </button>
      <FeatureFlags />
    </Section>
  );
}

// ── Users ─────────────────────────────────────────────────────────────

type UserRow = { user_id: string; email: string; role: string; is_active: boolean };

function UsersTab({ onSaved }: { onSaved: () => void }) {
  const [users, setUsers] = useState<UserRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(
    () => authFetch("/v1/admin/users").then((r) => r.json()).then((d) => setUsers(d.items)),
    [],
  );
  useEffect(() => { load(); }, [load]);

  async function setRole(user_id: string, role: string) {
    setError(null);
    const res = await authFetch(`/v1/admin/users/${user_id}/role`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(typeof body.detail === "string" ? body.detail : "update failed");
    } else onSaved();
    load();
  }

  return (
    <Section>
      <h2 className="font-display text-lg font-semibold">Users & roles</h2>
      {error && <p className="text-sm" style={{ color: "var(--loss)" }}>{error}</p>}
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[10px] uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
            <th className="pb-2">Email</th><th>Role</th>
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.user_id} className="border-t" style={{ borderColor: "var(--border)" }}>
              <td className="py-2">{u.email}</td>
              <td>
                <select
                  value={u.role}
                  onChange={(e) => setRole(u.user_id, e.target.value)}
                  className={inputCls}
                  aria-label={`Role for ${u.email}`}
                >
                  {["viewer", "member", "admin", "super_admin"].map((r) => (
                    <option key={r} value={r}>{r}</option>
                  ))}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Section>
  );
}

// ── Engine ────────────────────────────────────────────────────────────

function EngineTab({ onSaved }: { onSaved: () => void }) {
  const [cfg, setCfg] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    authFetch("/v1/admin/llm-config").then((r) => r.json()).then(setCfg);
  }, []);

  if (!cfg) return null;

  async function save() {
    await authFetch("/v1/admin/llm-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        llm_provider: cfg!.llm_provider,
        deep_think_llm: cfg!.deep_think_llm,
        quick_think_llm: cfg!.quick_think_llm,
        max_debate_rounds: Number(cfg!.max_debate_rounds),
        monthly_spend_cap_usd: cfg!.monthly_spend_cap_usd ? Number(cfg!.monthly_spend_cap_usd) : null,
      }),
    });
    onSaved();
  }

  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setCfg({ ...cfg, [k]: e.target.value });

  return (
    <Section>
      <h2 className="font-display text-lg font-semibold">Engine (LLM) configuration</h2>
      <p className="text-xs" style={{ color: "var(--ink-3)" }}>
        Applies to every real-engine run in this workspace. Deep-think handles the
        debate judge and Portfolio Manager; quick-think does data summarization.
      </p>
      <label className="flex items-center gap-3 text-sm">
        Provider
        <select value={String(cfg.llm_provider)} onChange={set("llm_provider")} className={inputCls}>
          {(cfg.providers as string[]).map((pr) => <option key={pr} value={pr}>{pr}</option>)}
        </select>
      </label>
      <label className="flex items-center gap-3 text-sm">
        Deep-think model
        <input value={String(cfg.deep_think_llm)} onChange={set("deep_think_llm")} className={`${inputCls} w-72 font-mono`} />
      </label>
      <label className="flex items-center gap-3 text-sm">
        Quick-think model
        <input value={String(cfg.quick_think_llm)} onChange={set("quick_think_llm")} className={`${inputCls} w-72 font-mono`} />
      </label>
      <label className="flex items-center gap-3 text-sm">
        Debate rounds
        <select value={String(cfg.max_debate_rounds)} onChange={set("max_debate_rounds")} className={inputCls}>
          {[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </label>
      <label className="flex items-center gap-3 text-sm">
        Monthly spend cap (USD, blank = none)
        <input type="number" min="0" value={cfg.monthly_spend_cap_usd == null ? "" : String(cfg.monthly_spend_cap_usd)}
          onChange={(e) => setCfg({ ...cfg, monthly_spend_cap_usd: e.target.value || null })}
          className={`${inputCls} w-28 font-mono`} />
      </label>
      <button type="button" onClick={save} className={`${btnCls} self-start`} style={btnStyle}>
        Save engine config
      </button>
    </Section>
  );
}

// ── Keys ──────────────────────────────────────────────────────────────

function KeysTab({ onSaved }: { onSaved: () => void }) {
  const [items, setItems] = useState<{ provider: string; key_last4: string }[]>([]);
  const [provider, setProvider] = useState("anthropic");
  const [key, setKey] = useState("");
  const load = useCallback(
    () => authFetch("/v1/admin/provider-keys").then((r) => r.json()).then((d) => setItems(d.items)),
    [],
  );
  useEffect(() => { load(); }, [load]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    await authFetch("/v1/admin/provider-keys", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider, key }),
    });
    setKey("");
    onSaved();
    load();
  }

  return (
    <Section>
      <h2 className="font-display text-lg font-semibold">Provider keys</h2>
      <p className="text-xs" style={{ color: "var(--ink-3)" }}>
        Encrypted at rest (AES-GCM). Write-only — values are never shown again.
      </p>
      <form onSubmit={save} className="flex flex-wrap items-center gap-2">
        <select value={provider} onChange={(e) => setProvider(e.target.value)} className={inputCls} aria-label="Provider">
          {["anthropic", "openai", "google", "deepseek", "openrouter", "ollama",
            "alpha_vantage", "polygon", "finnhub"].map((pr) => (
            <option key={pr} value={pr}>{pr}</option>
          ))}
        </select>
        <input required type="password" value={key} onChange={(e) => setKey(e.target.value)}
          placeholder="Paste key" className={`${inputCls} w-72 font-mono`} aria-label="API key" />
        <button type="submit" className={btnCls} style={btnStyle}>Store key</button>
      </form>
      <ul className="flex flex-col gap-1 text-sm">
        {items.map((k) => (
          <li key={k.provider} className="flex items-center gap-3">
            <span className="font-mono">{k.provider}</span>
            <span style={{ color: "var(--ink-3)" }}>••••{k.key_last4}</span>
            <button
              type="button"
              onClick={async () => {
                await authFetch(`/v1/admin/provider-keys/${k.provider}`, { method: "DELETE" });
                load();
              }}
              className="text-xs underline"
              style={{ color: "var(--ink-3)" }}
            >
              remove
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}

// ── Templates ─────────────────────────────────────────────────────────

type Template = { notif_type: string; title_tmpl: string | null; body_tmpl: string | null; customized: boolean };

function TemplatesTab({ onSaved }: { onSaved: () => void }) {
  const [items, setItems] = useState<Template[]>([]);
  const [variables, setVariables] = useState<string[]>([]);
  const [editing, setEditing] = useState<{ notif_type: string; title: string; body: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () => authFetch("/v1/admin/templates").then((r) => r.json()).then((d) => {
      setItems(d.items); setVariables(d.variables);
    }),
    [],
  );
  useEffect(() => { load(); }, [load]);

  async function save() {
    if (!editing) return;
    setError(null);
    const res = await authFetch("/v1/admin/templates", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        notif_type: editing.notif_type,
        title_tmpl: editing.title,
        body_tmpl: editing.body,
      }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(typeof body.detail === "string" ? body.detail : "invalid template");
      return;
    }
    setEditing(null);
    onSaved();
    load();
  }

  return (
    <Section>
      <h2 className="font-display text-lg font-semibold">Notification templates</h2>
      <p className="text-xs" style={{ color: "var(--ink-3)" }}>
        Variables: {variables.map((v) => `{${v}}`).join(" ")} · the research-not-advice
        footer is always appended and cannot be removed.
      </p>
      {items.map((t) => (
        <div key={t.notif_type} className="border-t pt-2" style={{ borderColor: "var(--border)" }}>
          <div className="flex items-center gap-3 text-sm">
            <span className="font-mono">{t.notif_type}</span>
            <span className="text-xs" style={{ color: t.customized ? "var(--gold)" : "var(--ink-3)" }}>
              {t.customized ? "customized" : "platform default"}
            </span>
            <button
              type="button"
              className="ml-auto text-xs underline"
              style={{ color: "var(--steel)" }}
              onClick={() =>
                setEditing({
                  notif_type: t.notif_type,
                  title: t.title_tmpl ?? "Your {ticker} deep-dive is ready",
                  body: t.body_tmpl ?? "Portfolio Manager rating: {action} ({rating}/5)",
                })
              }
            >
              edit
            </button>
            {t.customized && (
              <button
                type="button"
                className="text-xs underline"
                style={{ color: "var(--ink-3)" }}
                onClick={async () => {
                  await authFetch(`/v1/admin/templates/${t.notif_type}`, { method: "DELETE" });
                  onSaved(); load();
                }}
              >
                reset
              </button>
            )}
          </div>
          {editing?.notif_type === t.notif_type && (
            <div className="mt-2 flex flex-col gap-2">
              <input value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })}
                className={inputCls} aria-label="Title template" />
              <textarea value={editing.body} onChange={(e) => setEditing({ ...editing, body: e.target.value })}
                className={`${inputCls} h-20`} aria-label="Body template" />
              {error && <p className="text-xs" style={{ color: "var(--loss)" }}>{error}</p>}
              <span className="flex gap-2">
                <button type="button" onClick={save} className={btnCls} style={btnStyle}>Save</button>
                <button type="button" onClick={() => setEditing(null)} className="text-xs underline" style={{ color: "var(--ink-3)" }}>
                  cancel
                </button>
              </span>
            </div>
          )}
        </div>
      ))}
    </Section>
  );
}

// ── Usage & Audit ─────────────────────────────────────────────────────

function UsageTab() {
  const [usage, setUsage] = useState<{
    per_day: { day: string; runs: number }[];
    by_status: Record<string, number>;
    cost_usd_30d: number;
  } | null>(null);
  useEffect(() => {
    authFetch("/v1/admin/usage").then((r) => r.json()).then(setUsage);
  }, []);
  if (!usage) return null;
  const max = Math.max(1, ...usage.per_day.map((d) => d.runs));
  return (
    <Section>
      <h2 className="font-display text-lg font-semibold">Usage — last 30 days</h2>
      <div className="flex flex-wrap gap-6 text-sm">
        {Object.entries(usage.by_status).map(([s, n]) => (
          <span key={s}>{s}: <b className="font-mono">{n}</b></span>
        ))}
        <span>engine cost: <b className="font-mono">${usage.cost_usd_30d}</b></span>
      </div>
      <div className="flex h-24 items-end gap-1">
        {usage.per_day.map((d) => (
          <div key={d.day} title={`${d.day}: ${d.runs}`} className="flex-1 rounded-t"
            style={{ height: `${(d.runs / max) * 100}%`, background: "var(--steel)", minWidth: 3 }} />
        ))}
      </div>
      <p className="text-xs" style={{ color: "var(--ink-3)" }}>
        Full cost/latency analytics arrive with the observability phase (Langfuse).
      </p>
      <ValidationStats />
      <ServiceHealth />
    </Section>
  );
}

function ServiceHealth() {
  const [services, setServices] = useState<Record<string, { healthy: boolean; latency_ms?: number; error?: string }> | null>(null);
  useEffect(() => {
    authFetch("/v1/admin/services").then((r) => r.json()).then(setServices).catch(() => {});
  }, []);
  if (!services) return null;
  return (
    <div className="flex flex-col gap-2 border-t pt-3" style={{ borderColor: "var(--border)" }}>
      <h3 className="text-sm font-semibold">Sidecar services</h3>
      <div className="flex flex-wrap gap-6 text-sm">
        {Object.entries(services).map(([name, s]) => (
          <span key={name} className="flex items-center gap-1.5">
            <span aria-hidden style={{ color: s.healthy ? "var(--gain)" : "var(--loss)" }}>●</span>
            {name}
            <span className="font-mono text-xs" style={{ color: "var(--ink-3)" }}>
              {s.healthy ? `${s.latency_ms}ms` : (s.error ?? "down")}
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}

function ValidationStats() {
  const [stats, setStats] = useState<{
    by_status: Record<string, number>;
    total: number;
    failure_rate: number | null;
    cache_hit_rate: number | null;
    avg_duration_seconds: number | null;
    quota_per_day: number;
    quota_used_today: number;
  } | null>(null);
  useEffect(() => {
    authFetch("/v1/admin/validation-stats").then((r) => r.json()).then(setStats);
  }, []);
  if (!stats) return null;
  const pct = (v: number | null) => (v != null ? `${(v * 100).toFixed(1)}%` : "—");
  return (
    <div className="flex flex-col gap-2 border-t pt-3" style={{ borderColor: "var(--border)" }}>
      <h3 className="text-sm font-semibold">Quant validations (Vibe-Trading sidecar)</h3>
      <div className="flex flex-wrap gap-6 text-sm">
        {Object.entries(stats.by_status).map(([s, n]) => (
          <span key={s}>{s}: <b className="font-mono">{n}</b></span>
        ))}
        <span>failure rate: <b className="font-mono">{pct(stats.failure_rate)}</b></span>
        <span>cache hits: <b className="font-mono">{pct(stats.cache_hit_rate)}</b></span>
        <span>avg run: <b className="font-mono">{stats.avg_duration_seconds != null ? `${stats.avg_duration_seconds}s` : "—"}</b></span>
        <span>quota today: <b className="font-mono">{stats.quota_used_today}/{stats.quota_per_day}</b></span>
      </div>
    </div>
  );
}

function AuditTab() {
  const [items, setItems] = useState<{ id: number; action: string; target: Record<string, unknown>; created_at: string }[]>([]);
  useEffect(() => {
    authFetch("/v1/admin/audit-log").then((r) => r.json()).then((d) => setItems(d.items));
  }, []);
  return (
    <Section>
      <h2 className="font-display text-lg font-semibold">Audit log</h2>
      <ul className="flex flex-col gap-1 text-xs">
        {items.map((a) => (
          <li key={a.id} className="flex gap-3">
            <span className="font-mono" style={{ color: "var(--ink-3)" }}>
              {new Date(a.created_at).toLocaleString()}
            </span>
            <span className="font-semibold">{a.action}</span>
            <span style={{ color: "var(--ink-2)" }}>{JSON.stringify(a.target)}</span>
          </li>
        ))}
        {items.length === 0 && <li style={{ color: "var(--ink-3)" }}>No admin actions recorded yet.</li>}
      </ul>
    </Section>
  );
}
