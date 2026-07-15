"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { API, setToken } from "../../lib/auth";

export default function AuthPage() {
  const router = useRouter();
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
      if (!res.ok) throw new Error(body.detail ?? `${mode} failed`);
      setToken(body.access_token);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "request failed");
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-sm">
      <div className="glass p-8">
        <h1 className="font-display text-2xl mb-1">
          {mode === "login" ? "Sign in" : "Create your account"}
        </h1>
        <p className="text-sm mb-6" style={{ color: "var(--ink-2)" }}>
          {mode === "login"
            ? "Your research desk is waiting."
            : "Hire your digital research desk."}
        </p>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email"
            className="glass px-4 py-2 outline-none focus:ring-2"
            aria-label="Email"
          />
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password (min 8 characters)"
            className="glass px-4 py-2 outline-none focus:ring-2"
            aria-label="Password"
          />
          {needsMfa && (
            <input
              inputMode="numeric"
              pattern="[0-9]{6}"
              required
              value={mfaCode}
              onChange={(e) => setMfaCode(e.target.value)}
              placeholder="6-digit authenticator code"
              className="glass px-4 py-2 font-mono outline-none focus:ring-2"
              aria-label="MFA code"
            />
          )}
          <button
            type="submit"
            disabled={busy}
            className="mt-2 rounded-xl px-5 py-2 font-semibold text-sm disabled:opacity-50"
            style={{ background: "var(--steel)", color: "var(--ground)" }}
          >
            {busy ? "…" : mode === "login" ? "Sign in" : "Create account"}
          </button>
        </form>
        {error && (
          <p className="mt-3 text-sm" style={{ color: "var(--loss)" }}>
            {error}
          </p>
        )}
        <button
          type="button"
          onClick={() => setMode(mode === "login" ? "register" : "login")}
          className="mt-5 text-sm underline"
          style={{ color: "var(--steel)" }}
        >
          {mode === "login"
            ? "New here? Create an account"
            : "Already have an account? Sign in"}
        </button>
      </div>
    </div>
  );
}
