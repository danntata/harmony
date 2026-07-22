"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { API, authFetch, getToken } from "../../lib/auth";

/** FIN-A: the Fincept operator terminal, KasmVNC-streamed through Harmony's
 *  authenticated proxy. Admin-only; the container itself has no public port. */
export default function TerminalPage() {
  const router = useRouter();
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [lost, setLost] = useState(false);
  const [nonce, setNonce] = useState(0); // bump to force-reconnect the iframe

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    authFetch("/v1/auth/me")
      .then((r) => r.json())
      .then((me) => setAllowed(["admin", "super_admin"].includes(me.role)))
      .catch(() => setAllowed(false));
  }, [router]);

  // connection-lost detection via the authed health endpoint (a raw fetch of
  // the cookie-authed proxy would fail CORS from this origin and false-alarm)
  useEffect(() => {
    if (!allowed) return;
    const t = setInterval(() => {
      authFetch("/v1/admin/services")
        .then((r) => r.json())
        .then((s) => setLost(s.fincept ? !s.fincept.healthy : false))
        .catch(() => {}); // network blips never tear down the stream UI
    }, 15000);
    return () => clearInterval(t);
  }, [allowed]);

  const fullscreen = useCallback(() => {
    frameRef.current?.requestFullscreen?.();
  }, []);

  if (allowed === null) {
    return <div className="glass p-8 text-sm" style={{ color: "var(--ink-3)" }}>Loading…</div>;
  }
  if (!allowed) {
    return (
      <div className="glass p-8">
        <p className="font-display text-xl mb-2">Operator terminal</p>
        <p className="text-sm" style={{ color: "var(--ink-2)" }}>
          The Fincept terminal is an operator surface — admin access only.
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-[calc(100vh-7rem)] flex-col gap-2">
      <div className="glass flex items-center gap-3 px-4 py-2">
        <h1 className="font-display text-lg">Fincept Terminal</h1>
        <span className="rounded-full px-2 py-0.5 text-[9px] font-bold tracking-wider"
              style={{ color: "var(--steel)", background: "color-mix(in srgb, var(--steel) 14%, transparent)" }}>
          OPERATOR DECK · VIEW &amp; JUDGE, NEVER EXECUTE
        </span>
        <span className="ml-auto flex gap-2">
          <button type="button" onClick={() => { setLost(false); setNonce((n) => n + 1); }}
            className="rounded-lg px-3 py-1 text-xs" style={{ color: "var(--ink-2)" }}>
            Reconnect
          </button>
          <a
            href={`${API}/v1/terminal/session?access_token=${encodeURIComponent(getToken() ?? "")}&_=${Date.now()}`}
            target="_blank" rel="noopener noreferrer"
            className="rounded-lg px-3 py-1 text-xs" style={{ color: "var(--ink-2)" }}
            title="Open the terminal in its own browser tab (a fallback if embedding is blocked)">
            Open in new tab ↗
          </a>
          <button type="button" onClick={fullscreen}
            className="rounded-lg px-3 py-1 text-xs font-semibold"
            style={{ background: "var(--steel)", color: "var(--ground)" }}>
            Fullscreen
          </button>
        </span>
      </div>
      {lost ? (
        <div className="glass flex flex-1 flex-col items-center justify-center gap-2">
          <p className="font-display text-xl">Terminal stream lost</p>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>
            The fincept container is unreachable. It restarts automatically —
            reconnect in a few seconds.
          </p>
          <button type="button" onClick={() => { setLost(false); setNonce((n) => n + 1); }}
            className="rounded-xl px-4 py-1.5 text-sm font-semibold"
            style={{ background: "var(--steel)", color: "var(--ground)" }}>
            Reconnect now
          </button>
        </div>
      ) : (
        <iframe
          key={nonce}
          ref={frameRef}
          title="Fincept Terminal"
          src={`${API}/v1/terminal/session?access_token=${encodeURIComponent(getToken() ?? "")}&_=${nonce}-${Date.now()}`}
          className="glass flex-1 rounded-2xl"
          style={{ border: "1px solid var(--border)" }}
          allow="clipboard-read; clipboard-write; fullscreen"
        />
      )}
    </div>
  );
}
