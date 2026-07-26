"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { API, authFetch, getToken } from "../../lib/auth";

/* FIN-A: the Fincept operator terminal, KasmVNC-streamed through Harmony's
   authenticated proxy. Admin-only; the container has no public port.

   The proxy contract is unchanged — same session URL, same nonce-based
   reconnect, same health poll via /v1/admin/services (a raw fetch of the
   cookie-authed proxy would fail CORS from this origin and false-alarm). */

export default function TerminalPage() {
  const router = useRouter();
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [lost, setLost] = useState(false);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    authFetch("/v1/auth/me")
      .then((r) => r.json())
      .then((me) => setAllowed(["admin", "super_admin"].includes(me.role)))
      .catch(() => setAllowed(false));
  }, [router]);

  useEffect(() => {
    if (!allowed) return;
    const t = setInterval(() => {
      authFetch("/v1/admin/services")
        .then((r) => r.json())
        .then((s) => setLost(s.fincept ? !s.fincept.healthy : false))
        .catch(() => {});
    }, 15000);
    return () => clearInterval(t);
  }, [allowed]);

  const fullscreen = useCallback(() => {
    frameRef.current?.requestFullscreen?.();
  }, []);

  const reconnect = useCallback(() => {
    setLost(false);
    setNonce((n) => n + 1);
  }, []);

  if (allowed === null) {
    return <p className="dim">Loading…</p>;
  }

  if (!allowed) {
    return (
      <section className="card">
        <div className="empty">
          <p className="empty__title">Operator terminal</p>
          <p className="empty__body">
            The Fincept deck is an operator surface — admin access only.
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
          <h1 className="page-head__title mt-1">Terminal</h1>
          <p className="page-head__sub">
            The Fincept operator deck. View and judge here; execution stays in
            Harmony, on the demo book.
          </p>
        </div>
        <div className="page-head__actions">
          <span className="pill pill--outline">View &amp; judge · never execute</span>
          <button type="button" className="btn btn--ghost btn--sm" onClick={reconnect}>
            Reconnect
          </button>
          <a
            className="btn btn--ghost btn--sm"
            href={`${API}/v1/terminal/session?access_token=${encodeURIComponent(
              getToken() ?? "",
            )}&_=${Date.now()}`}
            target="_blank"
            rel="noopener noreferrer"
            title="Open in its own tab — the fallback if embedding is blocked"
          >
            New tab ↗
          </a>
          <button type="button" className="btn btn--primary btn--sm" onClick={fullscreen}>
            Fullscreen
          </button>
        </div>
      </div>

      {lost ? (
        <section className="card">
          <div className="empty">
            <p className="empty__title">Terminal stream lost</p>
            <p className="empty__body">
              The Fincept container is unreachable. It restarts on its own —
              reconnect in a few seconds.
            </p>
            <button type="button" className="btn btn--primary btn--sm mt-4" onClick={reconnect}>
              Reconnect now
            </button>
          </div>
        </section>
      ) : (
        <section
          className="card card--flush matte"
          style={{ height: "calc(100vh - 16rem)", minHeight: "28rem", overflow: "hidden" }}
        >
          <iframe
            key={nonce}
            ref={frameRef}
            title="Fincept Terminal"
            src={`${API}/v1/terminal/session?access_token=${encodeURIComponent(
              getToken() ?? "",
            )}&_=${nonce}-${Date.now()}`}
            style={{ width: "100%", height: "100%", border: 0, display: "block" }}
            allow="clipboard-read; clipboard-write; fullscreen"
          />
        </section>
      )}
    </>
  );
}
