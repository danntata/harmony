"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { authFetch, eventsBase, getToken } from "../lib/auth";
import { registerServiceWorker } from "../lib/push";

type Notif = {
  id: string;
  title: string;
  body: string;
  data: { path?: string };
  read: boolean;
  created_at: string;
};

export default function NotificationBell() {
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState<Notif[]>([]);
  const [open, setOpen] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const res = await authFetch("/v1/notifications?limit=15");
      const body = await res.json();
      setUnread(body.unread ?? 0);
      setItems(body.items ?? []);
    } catch {
      /* signed out */
    }
  }, []);

  useEffect(() => {
    if (!getToken()) return;
    registerServiceWorker().catch(() => {});
    load();
    // Live channel + slow poll fallback
    const es = new EventSource(
      `${eventsBase()}/v1/notifications/stream?access_token=${encodeURIComponent(getToken() ?? "")}`,
    );
    es.addEventListener("notification", () => load());
    const poll = setInterval(load, 60_000);
    return () => {
      es.close();
      clearInterval(poll);
    };
  }, [load]);

  useEffect(() => {
    function onDocClick(e: MouseEvent) {
      if (open && panelRef.current && !panelRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  async function openPanel() {
    setOpen(!open);
    if (!open && unread > 0) {
      await authFetch("/v1/notifications/read", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      setUnread(0);
    }
  }

  if (!getToken()) return null;

  return (
    <div className="relative" ref={panelRef}>
      <button
        type="button"
        onClick={openPanel}
        aria-label={`Notifications${unread ? ` (${unread} unread)` : ""}`}
        className="relative text-lg"
      >
        🔔
        {unread > 0 && (
          <span
            className="absolute -right-1.5 -top-1 rounded-full px-1 text-[10px] font-bold"
            style={{ background: "var(--gold)", color: "var(--ground)" }}
          >
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div
          className="glass absolute right-0 top-8 z-50 w-80 max-h-96 overflow-y-auto p-2"
          role="menu"
        >
          {items.length === 0 ? (
            <p className="p-3 text-sm" style={{ color: "var(--ink-3)" }}>
              No notifications yet.
            </p>
          ) : (
            items.map((n) => (
              <a
                key={n.id}
                href={n.data?.path ?? "/"}
                className="block rounded-lg p-2.5 text-sm hover:opacity-80"
                style={{ opacity: n.read ? 0.75 : 1 }}
              >
                <span className="font-semibold">{n.title}</span>
                <span className="block text-xs" style={{ color: "var(--ink-2)" }}>
                  {n.body}
                </span>
                <span className="block text-[10px]" style={{ color: "var(--ink-3)" }}>
                  {new Date(n.created_at).toLocaleString()}
                </span>
              </a>
            ))
          )}
          <span className="flex justify-center gap-4 p-2">
            <a href="/settings/notifications" className="text-xs underline" style={{ color: "var(--steel)" }}>
              Notification settings
            </a>
            <a href="/settings/security" className="text-xs underline" style={{ color: "var(--steel)" }}>
              Security & data
            </a>
          </span>
        </div>
      )}
    </div>
  );
}
