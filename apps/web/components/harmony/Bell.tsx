"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { authFetch, eventsBase, getToken } from "../../lib/auth";

/* Notifications, in Harmony markup. Same contracts as the surface it replaces:
   GET /v1/notifications for the list, an SSE stream for live arrivals, and
   POST /v1/notifications/read to clear the count when the panel is opened. */

type Notif = {
  id: string;
  notif_type: string;
  title: string;
  body: string;
  data?: { path?: string } | null;
  created_at: string;
  read_at?: string | null;
};

export default function Bell() {
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState<Notif[]>([]);
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await authFetch("/v1/notifications?limit=15");
      if (!res.ok) return;
      const body = await res.json();
      setUnread(body.unread ?? 0);
      setItems(body.items ?? []);
    } catch {
      /* a failed poll must never break the shell */
    }
  }, []);

  useEffect(() => {
    if (!getToken()) return;
    load();
    const es = new EventSource(
      `${eventsBase()}/v1/notifications/stream?access_token=${encodeURIComponent(
        getToken() ?? "",
      )}`,
    );
    es.onmessage = () => load();
    es.onerror = () => es.close();
    return () => es.close();
  }, [load]);

  // Dismiss on outside click and on Escape — the panel is a popover, not a
  // dialog, so it does not trap focus.
  useEffect(() => {
    if (!open) return;
    function onDown(e: MouseEvent) {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && unread > 0) {
      try {
        await authFetch("/v1/notifications/read", { method: "POST" });
        setUnread(0);
      } catch {
        /* clearing is best-effort */
      }
    }
  }

  return (
    <div ref={wrap} style={{ position: "relative" }}>
      <button
        type="button"
        className="btn btn--ghost btn--icon"
        onClick={toggle}
        aria-expanded={open}
        aria-label={`Notifications${unread ? ` (${unread} unread)` : ""}`}
      >
        <svg
          viewBox="0 0 24 24"
          width="17"
          height="17"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.7}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.7 21a2 2 0 0 1-3.4 0" />
        </svg>
        {unread > 0 ? (
          <span className="rail__badge" style={{ position: "absolute", top: 2, right: 2 }}>
            {unread > 9 ? "9+" : unread}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          className="palette"
          role="region"
          aria-label="Notifications"
          style={{
            position: "absolute",
            top: "calc(100% + var(--sp-2))",
            right: 0,
            width: "min(22rem, 90vw)",
            maxHeight: "60vh",
            overflowY: "auto",
            zIndex: "var(--z-overlay)",
          }}
        >
          {items.length === 0 ? (
            <div className="empty" style={{ padding: "var(--sp-6)" }}>
              <p className="empty__title">Nothing yet</p>
              <p className="empty__body">
                Completed analyses, contested signals and fills arrive here.
              </p>
            </div>
          ) : (
            <div className="palette__results">
              {items.map((n) => (
                <a
                  key={n.id}
                  className="palette__item"
                  href={n.data?.path ?? "/"}
                  onClick={() => setOpen(false)}
                >
                  <span className="col" style={{ minWidth: 0 }}>
                    <span className="t-sm w-600 truncate">{n.title}</span>
                    <span className="t-2xs dim">{n.body}</span>
                  </span>
                </a>
              ))}
            </div>
          )}
          <div className="palette__foot">
            <a className="t-2xs" href="/settings/notifications">
              Notification settings
            </a>
          </div>
        </div>
      ) : null}
    </div>
  );
}
