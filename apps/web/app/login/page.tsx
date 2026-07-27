"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { API, setToken } from "../../lib/auth";
import { useBrandName } from "../../lib/brand-name";

/* The first thing anyone sees. Renders outside the shell (it is in
   BARE_ROUTES) — navigation you cannot use yet is a dead end. */

export default function AuthPage() {
  const router = useRouter();
  const brandName = useBrandName();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [needsMfa, setNeedsMfa] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`${API}/v1/auth/${mode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email,
          password,
          ...(needsMfa && mfaCode ? { mfa_code: mfaCode } : {}),
        }),
      });
      const body = await res.json();
      if (res.status === 401 && body.detail === "mfa_required") {
        setNeedsMfa(true);
        setBusy(false);
        return;
      }
      // The login endpoint is rate-limited; say so plainly rather than
      // showing a bare status code.
      if (res.status === 429) {
        const retry = res.headers.get("Retry-After");
        throw new Error(
          `Too many attempts. Try again${retry ? ` in ${retry}s` : " shortly"}.`,
        );
      }
      if (!res.ok) throw new Error(body.detail ?? "That did not work.");
      setToken(body.access_token);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
      setBusy(false);
    }
  }

  return (
    <div style={{ maxWidth: "26rem", margin: "var(--sp-16) auto 0" }}>
      <div className="row gap-3 mb-6" style={{ alignItems: "center" }}>
        <span className="rail__mark" aria-hidden="true">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
            <path d="M12 3 18 12 12 21 6 12Z" />
          </svg>
        </span>
        <span className="rail__name">{brandName}</span>
      </div>

      <section className="card card--raised">
        <p className="label label--accent">
          {mode === "login" ? "Welcome back" : "Get started"}
        </p>
        <h1 className="page-head__title mt-1">
          {mode === "login" ? "Sign in" : "Create your account"}
        </h1>
        <p className="t-sm muted mt-2">
          {mode === "login"
            ? "Your research desk is waiting."
            : "Five agent teams, an independent quant desk, and a gate before anything moves."}
        </p>

        <form onSubmit={submit} className="col gap-3 mt-5">
          <div className="col gap-2">
            <label className="label" htmlFor="email">Email</label>
            <div className="field">
              <input
                id="email" className="field__input" type="email" required
                autoComplete="email" value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@fund.com"
              />
            </div>
          </div>

          <div className="col gap-2">
            <label className="label" htmlFor="password">Password</label>
            <div className="field">
              <input
                id="password" className="field__input" type="password" required
                minLength={8}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 8 characters"
              />
            </div>
          </div>

          {needsMfa ? (
            <div className="col gap-2">
              <label className="label" htmlFor="mfa">Authenticator code</label>
              <div className="field">
                <input
                  id="mfa" className="field__input mono" inputMode="numeric"
                  pattern="[0-9]{6}" required autoComplete="one-time-code"
                  value={mfaCode} onChange={(e) => setMfaCode(e.target.value)}
                  placeholder="000000"
                />
              </div>
              <p className="t-2xs dim">Six digits from your authenticator app.</p>
            </div>
          ) : null}

          <button type="submit" className="btn btn--primary btn--block mt-2" disabled={busy}>
            {busy ? "Working…" : mode === "login" ? "Sign in" : "Create account"}
          </button>
        </form>

        {error ? (
          <p className="t-sm mt-3">
            <span className="pill pill--loss">Not signed in</span>{" "}
            <span className="muted">{error}</span>
          </p>
        ) : null}

        <div className="card__divider" />

        <button
          type="button"
          className="btn btn--ghost btn--sm"
          onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(null); }}
        >
          {mode === "login"
            ? "New here? Create an account"
            : "Already have an account? Sign in"}
        </button>
      </section>

      <p className="t-2xs dim mt-4" style={{ textAlign: "center" }}>
        {brandName} produces research and analysis. It does not provide
        investment advice. <a href="/legal">Legal &amp; disclosures</a>
      </p>
    </div>
  );
}
