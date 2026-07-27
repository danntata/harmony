"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, clearToken, getToken } from "../../../lib/auth";

/* Security & data. Three things live here and they are not peers: a control you
   should turn on, a right you can exercise at any time, and an action that
   cannot be undone. The last one is set apart rather than dressed in red — the
   confirmation step is the guard, colour is only the signal. */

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
    authFetch("/v1/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((me) => { if (me) setMfaEnabled(me.mfa_enabled); })
      .catch(() => {});
  }, [router]);

  async function startSetup() {
    setError(null);
    const res = await authFetch("/v1/auth/mfa/setup", { method: "POST" });
    if (res.ok) setSetup(await res.json());
    else setError("Could not start setup. Try again.");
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
      setMsg("Two-factor is on. Your authenticator is needed at every sign-in.");
    } else {
      const body = await res.json().catch(() => ({}));
      setError(typeof body.detail === "string" ? body.detail : "That code wasn't accepted.");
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
    if (res.ok) { setMfaEnabled(false); setCode(""); setMsg("Two-factor is off."); }
    else setError("That code wasn't accepted.");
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
      setError(typeof body.detail === "string" ? body.detail : "Deletion failed.");
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Settings</p>
          <h1 className="page-head__title mt-1">Security &amp; data</h1>
          <p className="page-head__sub">
            Who can reach this account, what you can take with you, and how to
            leave.
          </p>
        </div>
        <div className="page-head__actions">
          {mfaEnabled === null ? null : (
            <span className={`pill pill--${mfaEnabled ? "gain" : "warn"}`}>
              {mfaEnabled ? "2FA on" : "2FA off"}
            </span>
          )}
        </div>
      </div>

      {msg ? <p className="t-sm mt-1"><span className="pill pill--gain">Done</span> <span className="muted">{msg}</span></p> : null}
      {error ? <p className="t-sm mt-1"><span className="pill pill--loss">Failed</span> <span className="muted">{error}</span></p> : null}

      <section className="grid g-12 gap-4 mt-4">
        <div className="col-7 card">
          <div className="card__head">
            <h2 className="card__title">Two-factor authentication</h2>
            <span className="t-2xs dim">time-based code · TOTP</span>
          </div>

          {mfaEnabled === null ? (
            <p className="dim">Loading…</p>
          ) : mfaEnabled ? (
            <>
              <p className="t-sm muted">
                A password alone no longer opens this account. To turn it off,
                confirm with a current code from your authenticator.
              </p>
              <form onSubmit={disable} className="row gap-2 row--wrap mt-3">
                <div className="field" style={{ width: "11rem" }}>
                  <input
                    className="field__input mono" value={code} inputMode="numeric"
                    autoComplete="one-time-code" placeholder="000000"
                    onChange={(ev) => setCode(ev.target.value)} aria-label="Authenticator code"
                  />
                </div>
                <button type="submit" className="btn btn--ghost">Turn off</button>
              </form>
            </>
          ) : setup ? (
            <>
              <p className="t-sm muted">
                Add this secret to your authenticator app — or open the link on a
                device that has one — then confirm with the code it shows.
              </p>
              <p className="mono t-xs card--inset card mt-3" style={{ wordBreak: "break-all" }}>
                {setup.secret}
              </p>
              <p className="mt-2">
                <a className="t-xs" href={setup.otpauth_uri} style={{ color: "var(--accent)" }}>
                  Open in authenticator →
                </a>
              </p>
              <form onSubmit={enable} className="row gap-2 row--wrap mt-3">
                <div className="field" style={{ width: "11rem" }}>
                  <input
                    className="field__input mono" value={code} inputMode="numeric"
                    autoComplete="one-time-code" placeholder="6-digit code"
                    onChange={(ev) => setCode(ev.target.value)} aria-label="Confirmation code"
                  />
                </div>
                <button type="submit" className="btn btn--primary">Confirm &amp; enable</button>
                <button type="button" className="btn btn--ghost" onClick={() => { setSetup(null); setCode(""); }}>
                  Cancel
                </button>
              </form>
            </>
          ) : (
            <>
              <p className="t-sm muted">
                This account holds trading research and broker credentials. A
                second factor is the single largest improvement you can make to
                its security.
              </p>
              <button type="button" onClick={startSetup} className="btn btn--primary mt-3">
                Set up authenticator
              </button>
            </>
          )}
        </div>

        <div className="col-5 col gap-4">
          <div className="card">
            <div className="card__head">
              <h2 className="card__title">Export your data</h2>
            </div>
            <p className="t-sm muted">
              One JSON bundle with everything linked to your account — analyses,
              ideas, journals, preferences. Yours to keep, at any time, without
              asking.
            </p>
            <button type="button" onClick={exportData} className="btn btn--secondary mt-3">
              Download export
            </button>
          </div>

          <div className="card card--accent">
            <div className="card__head">
              <h2 className="card__title">Delete this account</h2>
            </div>
            <p className="t-sm muted">
              Permanent, and it takes effect immediately. Your personal data is
              removed; analyses you triggered stay with the workspace,
              anonymised, because other members&apos; work references them.
            </p>
            {!confirmDelete ? (
              <button type="button" onClick={() => setConfirmDelete(true)} className="btn btn--ghost mt-3">
                Delete my account…
              </button>
            ) : (
              <form onSubmit={deleteAccount} className="col gap-2 mt-3">
                <label className="label" htmlFor="delpw">Confirm with your password</label>
                <div className="field">
                  <input
                    id="delpw" className="field__input" type="password" required
                    value={deletePw} onChange={(ev) => setDeletePw(ev.target.value)}
                    autoComplete="current-password"
                  />
                </div>
                <div className="row gap-2 mt-1">
                  <button type="submit" className="btn btn--danger">Permanently delete</button>
                  <button type="button" className="btn btn--ghost" onClick={() => { setConfirmDelete(false); setDeletePw(""); }}>
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      </section>
    </>
  );
}
