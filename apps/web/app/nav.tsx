"use client";

import { useEffect, useState } from "react";
import { authFetch, clearToken, getToken } from "../lib/auth";
import { useFlags } from "../lib/flags";

export default function AuthNav() {
  const flags = useFlags();
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [halted, setHalted] = useState(false);

  useEffect(() => {
    const has = Boolean(getToken());
    setSignedIn(has);
    if (has) {
      authFetch("/v1/auth/me")
        .then((r) => r.json())
        .then((me) => setIsAdmin(["admin", "super_admin"].includes(me.role)))
        .catch(() => {});
      const poll = () =>
        authFetch("/v1/execution/status")
          .then((r) => r.json())
          .then((s) => setHalted(Boolean(s.enabled && s.halted)))
          .catch(() => {});
      poll();
      const t = setInterval(poll, 60000);
      return () => clearInterval(t);
    }
  }, []);

  if (signedIn === null) return <span className="ml-auto" />;

  return (
    <span className="ml-auto flex items-center gap-4 text-sm">
      {signedIn && halted && (
        <a
          href="/portfolio"
          className="rounded-full px-2.5 py-0.5 text-[10px] font-bold tracking-wider"
          style={{ color: "var(--loss)", background: "color-mix(in srgb, var(--loss) 15%, transparent)" }}
          title="Kill switch engaged — all demo trading halted"
        >
          ⛔ TRADING HALTED
        </a>
      )}
      {signedIn && (
        <>
          <a href="/" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Analyze
          </a>
          <a href="/strategy-hub" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Strategy Hub
          </a>
          <a href="/ideas" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Ideas
          </a>
          <a href="/watchlist" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Watchlist
          </a>
          <a href="/portfolio" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Portfolio
          </a>
          {flags?.markets && (
            <a href="/markets" className="hover:underline" style={{ color: "var(--ink-2)" }}>
              Markets
            </a>
          )}
          <a href="/performance" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Performance
          </a>
          <a href="/lab" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Lab
          </a>
          <a href="/shadow" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Shadow
          </a>
          <a href="/autonomy" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Autonomy
          </a>
          {isAdmin && (
            <a href="/terminal" className="hover:underline" style={{ color: "var(--gold)" }}>
              Terminal
            </a>
          )}
          {isAdmin && (
            <a href="/admin" className="hover:underline" style={{ color: "var(--gold)" }}>
              Admin
            </a>
          )}
        </>
      )}
      {signedIn ? (
        <button
          type="button"
          className="underline"
          style={{ color: "var(--ink-2)" }}
          onClick={() => {
            clearToken();
            window.location.href = "/login";
          }}
        >
          Sign out
        </button>
      ) : (
        <a href="/login" className="underline" style={{ color: "var(--steel)" }}>
          Sign in
        </a>
      )}
    </span>
  );
}
