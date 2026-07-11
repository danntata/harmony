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
    <span className="ml-auto text-sm">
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
