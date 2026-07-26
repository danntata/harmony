"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { API, authFetch, getToken } from "../../lib/auth";

/* FIN-A: the Fincept operator deck, KasmVNC-streamed through Harmony's
   authenticated proxy. Admin-only; the container has no public port.

   WHY THIS IS A LAUNCH PAD AND NOT AN EMBED (decided 2026-07-26).
   The stream itself is sound — it renders correctly in its own tab. What is
   not sound is embedding it: the KasmVNC socket needs Harmony's terminal
   cookie, and in a cross-site iframe (web :3000 inside api :8000) that cookie
   must be SameSite=None; Secure; Partitioned. Browsers will not deliver that
   over plain http, and Chrome keeps tightening third-party cookie rules, so
   the embed fails in dev and is one policy change from failing in production.

   A 1024x768 VNC canvas squeezed into a card was also the worst way to use a
   desktop terminal. So the deck opens in its own window, where it has the
   whole screen and no cookie-partitioning problem, and this page becomes what
   it should always have been: the door, plus what to do once you are through. */

type Services = Record<string, { healthy: boolean; status_code: number; latency_ms: number | null }>;

const RECIPES: { title: string; call: string; why: string }[] = [
  {
    title: "Understand a contested signal",
    call: 'explain_signal("<signal-id>")',
    why: "Per-lens breakdown — technical, fundamental, news, sentiment, risk — plus the debate and the final decision.",
  },
  {
    title: "Record your judgment",
    call: 'set_signal_status("<signal-id>", "approve" | "reject" | "needs_review")',
    why: "A reject removes the signal from automation eligibility, re-checked again at placement.",
  },
  {
    title: "Leave institutional memory",
    call: 'attach_operator_note("<signal-id>", "why I overrode this")',
    why: "Insert-only and versioned; it surfaces on the signal card and in the audit thread.",
  },
  {
    title: "See the whole thread",
    call: 'get_signal_thread("<signal-id>")',
    why: "Thesis → validation → orders → fills → notes, in order.",
  },
];

export default function TerminalPage() {
  const router = useRouter();
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [services, setServices] = useState<Services | null>(null);

  const load = useCallback(() => {
    authFetch("/v1/admin/services")
      .then((r) => (r.ok ? r.json() : null))
      .then(setServices)
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    authFetch("/v1/auth/me")
      .then((r) => r.json())
      .then((me) => setAllowed(["admin", "super_admin"].includes(me.role)))
      .catch(() => setAllowed(false));
  }, [router]);

  useEffect(() => {
    if (!allowed) return;
    load();
    const t = setInterval(load, 15_000);
    return () => clearInterval(t);
  }, [allowed, load]);

  if (allowed === null) return <p className="dim">Loading…</p>;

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

  const fincept = services?.fincept;
  const up = fincept?.healthy ?? null;
  // The session URL carries the JWT: the proxy exchanges it for a
  // terminal-scoped cookie and redirects into the stream.
  const href = `${API}/v1/terminal/session?access_token=${encodeURIComponent(
    getToken() ?? "",
  )}&_=${Date.now()}`;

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
        </div>
      </div>

      <section className="card card--raised card--accent" aria-labelledby="open-h">
        <div className="card__head">
          <div>
            <p className="label label--accent">Operator deck</p>
            <h2 className="card__title mt-1" id="open-h">
              {up === null ? "Checking the deck…"
                : up ? "Ready — opens in its own window"
                  : "The deck is not reachable"}
            </h2>
          </div>
          {up === null ? null : up ? (
            <span className="live">
              Online{fincept?.latency_ms != null ? ` · ${fincept.latency_ms}ms` : ""}
            </span>
          ) : (
            <span className="pill pill--loss">Down</span>
          )}
        </div>

        <p className="t-md muted">
          The deck runs as a streamed desktop application. It opens in a
          separate window so it gets the whole screen, keyboard and clipboard —
          an embedded frame gave it a cramped canvas and depended on
          third-party cookie rules that browsers no longer guarantee.
        </p>

        <div className="row gap-2 row--wrap mt-4">
          <a
            className="btn btn--primary"
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            aria-disabled={up === false}
          >
            Open the terminal ↗
          </a>
          <button type="button" className="btn btn--ghost btn--sm" onClick={load}>
            Re-check
          </button>
        </div>

        {up === false ? (
          <p className="t-sm mt-3">
            <span className="pill pill--loss">Unreachable</span>{" "}
            <span className="muted">
              The container restarts on its own. If it stays down, the usual
              cause is a stale X lock wedging the display server — recreate the
              container rather than restarting it.
            </span>
          </p>
        ) : null}
      </section>

      <section className="card" aria-labelledby="recipes-h">
        <div className="card__head">
          <h2 className="card__title" id="recipes-h">What to do in there</h2>
          <span className="t-2xs dim">MCP calls the deck exposes</span>
        </div>

        <div className="grid g-2 gap-4">
          {RECIPES.map((r) => (
            <div className="card card--inset" key={r.title} style={{ padding: "var(--sp-4)" }}>
              <p className="w-600">{r.title}</p>
              <p className="mono t-xs mt-2" style={{ color: "var(--accent-text)", wordBreak: "break-all" }}>
                {r.call}
              </p>
              <p className="t-sm muted mt-2">{r.why}</p>
            </div>
          ))}
        </div>

        <p className="t-2xs dim mt-4">
          Your judgment lands back on the signal card and the Journey board
          within a few seconds — nothing needs refreshing here.
        </p>
      </section>
    </>
  );
}
