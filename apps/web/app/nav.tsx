"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { authFetch, clearToken, getToken } from "../lib/auth";
import { useFlags } from "../lib/flags";
import CommandPalette from "../components/CommandPalette";

// PS-C: the 12 flat entries regroup into 6 groups. Grouping (not deletion) is
// where the leanness comes from. Route map: docs/nav-route-map.md.
type NavItem = { label: string; href: string; admin?: boolean; flag?: string };
type NavGroup = { label: string; items: NavItem[]; admin?: boolean };

const GROUPS: NavGroup[] = [
  {
    label: "Trade Desk",
    items: [
      { label: "Dashboard", href: "/" },
      { label: "Ideas", href: "/ideas" },
      { label: "Portfolio", href: "/portfolio" },
      { label: "Watchlist", href: "/watchlist" },
    ],
  },
  {
    label: "Pipeline",
    items: [
      { label: "Journey", href: "/journey" },
      { label: "Autonomy", href: "/autonomy" },
    ],
  },
  {
    label: "Research",
    items: [
      { label: "Strategy Hub", href: "/strategy-hub" },
      { label: "Lab", href: "/lab" },
    ],
  },
  {
    label: "Insight",
    items: [
      { label: "Performance", href: "/performance" },
      { label: "Shadow", href: "/shadow" },
      { label: "Markets", href: "/markets", flag: "markets" },
    ],
  },
  {
    label: "Terminal",
    admin: true,
    items: [{ label: "Terminal", href: "/terminal", admin: true }],
  },
  {
    label: "Operate",
    items: [
      { label: "Admin", href: "/admin", admin: true },
      { label: "Notifications", href: "/settings/notifications" },
      { label: "Security", href: "/settings/security" },
    ],
  },
];

function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

export default function AuthNav() {
  const flags = useFlags();
  const pathname = usePathname() ?? "/";
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [halted, setHalted] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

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

  // ⌘K / Ctrl-K opens the command palette anywhere.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // close the current dropdown on route change
  useEffect(() => setOpen(null), [pathname]);

  function visibleItems(g: NavGroup): NavItem[] {
    return g.items.filter((it) => {
      if (it.admin && !isAdmin) return false;
      if (it.flag && !flags?.[it.flag]) return false;
      return true;
    });
  }

  function enter(label: string) {
    if (closeTimer.current) clearTimeout(closeTimer.current);
    setOpen(label);
  }
  function leave() {
    if (closeTimer.current) clearTimeout(closeTimer.current);
    closeTimer.current = setTimeout(() => setOpen(null), 120);
  }

  if (signedIn === null) return <span className="ml-auto" />;

  const linkStyle = { color: "var(--ink-2)" } as const;

  return (
    <span className="ml-auto flex items-center gap-2 text-sm">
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
        <nav className="flex items-center gap-1" aria-label="Primary">
          {GROUPS.map((g) => {
            const items = visibleItems(g);
            if (items.length === 0) return null;
            const active = items.some((it) => isActive(pathname, it.href));
            const isTerminal = g.label === "Terminal";

            // single-item group → render as a direct link (no dropdown)
            if (items.length === 1) {
              const it = items[0];
              return (
                <a
                  key={g.label}
                  href={it.href}
                  className="rounded-lg px-2.5 py-1 hover:underline"
                  style={{
                    color: isTerminal ? "var(--gold)" : "var(--ink-2)",
                    background: active ? "color-mix(in srgb, var(--steel) 14%, transparent)" : "transparent",
                    fontWeight: active ? 600 : 400,
                  }}
                >
                  {g.label}
                </a>
              );
            }

            return (
              <div
                key={g.label}
                className="relative"
                onMouseEnter={() => enter(g.label)}
                onMouseLeave={leave}
              >
                <button
                  type="button"
                  className="rounded-lg px-2.5 py-1"
                  aria-expanded={open === g.label}
                  aria-haspopup="menu"
                  onClick={() => setOpen((v) => (v === g.label ? null : g.label))}
                  style={{
                    color: "var(--ink-2)",
                    background: active ? "color-mix(in srgb, var(--steel) 14%, transparent)" : "transparent",
                    fontWeight: active ? 600 : 400,
                  }}
                >
                  {g.label}
                </button>
                {open === g.label && (
                  <div
                    role="menu"
                    className="glass absolute right-0 z-50 mt-1 flex min-w-[9rem] flex-col overflow-hidden rounded-xl p-1 shadow-lg"
                    style={{ border: "1px solid var(--border)" }}
                  >
                    {items.map((it) => (
                      <a
                        key={it.href}
                        href={it.href}
                        role="menuitem"
                        className="rounded-lg px-3 py-1.5 hover:underline"
                        style={{
                          color: it.admin ? "var(--gold)" : "var(--ink-2)",
                          background: isActive(pathname, it.href)
                            ? "color-mix(in srgb, var(--steel) 14%, transparent)"
                            : "transparent",
                          fontWeight: isActive(pathname, it.href) ? 600 : 400,
                        }}
                      >
                        {it.label}
                      </a>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </nav>
      )}

      {signedIn && (
        <button
          type="button"
          onClick={() => setPaletteOpen(true)}
          className="flex items-center gap-1 rounded-lg px-2 py-1"
          title="Search & jump (⌘K)"
          style={{ color: "var(--ink-3)", border: "1px solid var(--border)" }}
        >
          <span aria-hidden>⌘K</span>
        </button>
      )}

      {signedIn ? (
        <button
          type="button"
          className="underline"
          style={linkStyle}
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

      {signedIn && (
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          isAdmin={isAdmin}
          flags={flags}
        />
      )}
    </span>
  );
}
