"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, clearToken, getToken } from "../../../lib/auth";

const inputCls = "glass px-3 py-1.5 text-sm outline-none";
const btnStyle = { background: "var(--steel)", color: "var(--ground)" } as const;

export default function SecurityPage() {
  const router = useRouter();
  const [mfaEnabled, setMfaEnabled] = useState<boolean | null>(null);
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [deletePw, setDeletePw] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    authFetch("/v1/auth/me").then((r) => r.json()).then((me) => setMfaEnabled(me.mfa_enabled));
  }, [router]);

  async function startSetup() {
    setError(null);
    const res = await authFetch("/v1/auth/mfa/setup", { method: "POST" });
    if (res.ok) setSetup(await res.json());
  }

  async function enable(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await authFetch("/v1/auth/mfa/enable", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    if (res.ok) {
      setMfaEnabled(true); setSetup(null); setCode("");
      setMsg("MFA enabled — you'll need your authenticator at every sign-in.");
    } else {
      const body = await res.json().catch(() => ({}));
      setError(typeof body.detail === "string" ? body.detail : "invalid code");
    }
  }

  async function disable(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await authFetch("/v1/auth/mfa/disable", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    if (res.ok) { setMfaEnabled(false); setCode(""); setMsg("MFA disabled."); }
    else setError("invalid code");
  }

  async function exportData() {
    const res = await authFetch("/v1/me/export");
    const blob = new Blob([JSON.stringify(await res.json(), null, 2)], {
      type: "application/json",
    });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "harmony-export.json";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  async function deleteAccount(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await authFetch("/v1/me/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: deletePw }),
    });
    if (res.status === 204) {
      clearToken();
      window.location.href = "/login";
    } else {
      const body = await res.json().catch(() => ({}));
      setError(typeof body.detail === "string" ? body.detail : "deletion failed");
    }
  }

  return (
    <div className="mx-auto flex max-w-xl flex-col gap-5">
      <div className="glass px-5 py-3">
        <h1 className="font-display text-2xl">Security & data</h1>
        {msg && <p className="text-xs" style={{ color: "var(--gain)" }}>{msg}</p>}
        {error && <p className="text-xs" style={{ color: "var(--loss)" }}>{error}</p>}
      </div>

      <section className="glass p-5">
        <h2 className="mb-1 font-display text-lg font-semibold">
          Two-factor authentication
        </h2>
        {mfaEnabled === null ? null : mfaEnabled ? (
          <form onSubmit={disable} className="flex flex-wrap items-center gap-2">
            <span className="text-sm" style={{ color: "var(--gain)" }}>
              ✓ Enabled
            </span>
            <input value={code} onChange={(e) => setCode(e.target.value)}
              placeholder="Code to disable" className={`${inputCls} w-44 font-mono`}
              aria-label="MFA code" />
            <button type="submit" className="rounded-xl px-4 py-1.5 text-sm font-semibold" style={btnStyle}>
              Disable
            </button>
          </form>
        ) : setup ? (
          <div className="flex flex-col gap-2 text-sm">
            <p style={{ color: "var(--ink-2)" }}>
              Add this secret to your authenticator app (or open the link on a
              device with one installed), then confirm with a code:
            </p>
            <code className="glass px-3 py-2 font-mono text-xs break-all">{setup.secret}</code>
            <a href={setup.otpauth_uri} className="text-xs underline" style={{ color: "var(--steel)" }}>
              Open in authenticator
            </a>
            <form onSubmit={enable} className="flex gap-2">
              <input value={code} onChange={(e) => setCode(e.target.value)}
                placeholder="6-digit code" className={`${inputCls} w-40 font-mono`}
                aria-label="Confirmation code" />
              <button type="submit" className="rounded-xl px-4 py-1.5 text-sm font-semibold" style={btnStyle}>
                Confirm & enable
              </button>
            </form>
          </div>
        ) : (
          <button type="button" onClick={startSetup}
            className="rounded-xl px-4 py-1.5 text-sm font-semibold" style={btnStyle}>
            Set up authenticator
          </button>
        )}
      </section>

      <section className="glass p-5">
        <h2 className="mb-1 font-display text-lg font-semibold">Export your data</h2>
        <p className="mb-3 text-sm" style={{ color: "var(--ink-2)" }}>
          One JSON bundle with everything linked to your account.
        </p>
        <button type="button" onClick={exportData}
          className="rounded-xl px-4 py-1.5 text-sm font-semibold" style={btnStyle}>
          Download export
        </button>
      </section>

      <section className="glass border-l-4 p-5" style={{ borderLeftColor: "var(--loss)" }}>
        <h2 className="mb-1 font-display text-lg font-semibold">Delete account</h2>
        <p className="mb-3 text-sm" style={{ color: "var(--ink-2)" }}>
          Permanent. Your personal data is removed; analyses you triggered stay
          with the workspace, anonymized.
        </p>
        {!confirmDelete ? (
          <button type="button" onClick={() => setConfirmDelete(true)}
            className="rounded-xl px-4 py-1.5 text-sm font-semibold"
            style={{ background: "var(--loss)", color: "var(--ground)" }}>
            Delete my account…
          </button>
        ) : (
          <form onSubmit={deleteAccount} className="flex flex-wrap items-center gap-2">
            <input type="password" required value={deletePw}
              onChange={(e) => setDeletePw(e.target.value)}
              placeholder="Confirm password" className={`${inputCls} w-52`}
              aria-label="Password confirmation" />
            <button type="submit" className="rounded-xl px-4 py-1.5 text-sm font-semibold"
              style={{ background: "var(--loss)", color: "var(--ground)" }}>
              Permanently delete
            </button>
            <button type="button" onClick={() => setConfirmDelete(false)}
              className="text-xs underline" style={{ color: "var(--ink-3)" }}>
              cancel
            </button>
          </form>
        )}
      </section>
    </div>
  );
}
