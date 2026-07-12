"use client";

import { useEffect, useState } from "react";
import { authFetch, clearToken, getToken } from "../lib/auth";

export default function AuthNav() {
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);

  useEffect(() => {
    const has = Boolean(getToken());
    setSignedIn(has);
    if (has) {
      authFetch("/v1/auth/me")
        .then((r) => r.json())
        .then((me) => setIsAdmin(["admin", "super_admin"].includes(me.role)))
        .catch(() => {});
    }
  }, []);

  if (signedIn === null) return <span className="ml-auto" />;

  return (
    <span className="ml-auto flex items-center gap-4 text-sm">
      {signedIn && (
        <>
          <a href="/" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Analyze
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
          <a href="/markets" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Markets
          </a>
          <a href="/performance" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Performance
          </a>
          <a href="/lab" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Lab
          </a>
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
