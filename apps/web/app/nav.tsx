"use client";

import { useEffect, useState } from "react";
import { clearToken, getToken } from "../lib/auth";

export default function AuthNav() {
  const [signedIn, setSignedIn] = useState<boolean | null>(null);

  useEffect(() => {
    setSignedIn(Boolean(getToken()));
  }, []);

  if (signedIn === null) return <span className="ml-auto" />;

  return (
    <span className="ml-auto flex items-center gap-4 text-sm">
      {signedIn && (
        <>
          <a href="/" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Analyze
          </a>
          <a href="/watchlist" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Watchlist
          </a>
          <a href="/portfolio" className="hover:underline" style={{ color: "var(--ink-2)" }}>
            Portfolio
          </a>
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
