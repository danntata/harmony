/* The rail definition. Single source of truth — the rail, the command palette
   and the dead-link crawler all read this, so they cannot drift apart.

   Five groups, eleven destinations. The mockup shipped three groups; Pipeline
   and Operate are added in the same language to house the surfaces this
   product has and the mockup did not. Consolidation is deliberate: surfaces
   that would each have claimed a rail slot (Ideas, Shadow, Lab, Settings)
   live as tabs inside a sibling, because a seventeen-item rail is not a rail. */

import type { ReactNode } from "react";

export type NavItem = {
  label: string;
  href: string;
  /** Admin-only destinations are hidden entirely, not disabled. */
  admin?: boolean;
  /** Gated behind a runtime feature flag of this name. */
  flag?: string;
  /** Absorbed surfaces, surfaced in the palette so they stay reachable. */
  aliases?: string[];
  icon: ReactNode;
};

export type NavGroup = { label: string; items: NavItem[] };

const s = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.7,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  viewBox: "0 0 24 24",
  "aria-hidden": true,
};

export const NAV: NavGroup[] = [
  {
    label: "Workspace",
    items: [
      {
        label: "Today",
        href: "/",
        icon: <svg {...s}><path d="M3 10.5 12 3l9 7.5V21H3z" /></svg>,
      },
      {
        label: "Dashboard",
        href: "/dashboard",
        aliases: ["Portfolio", "Watchlist"],
        icon: <svg {...s}><path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z" /></svg>,
      },
      {
        label: "Performance",
        href: "/performance",
        aliases: ["Shadow"],
        icon: <svg {...s}><path d="M3 20h18M6 16V9M11 16V5M16 16v-4M21 16v-7" /></svg>,
      },
      {
        /* Retired in PS-B in favour of the Terminal, but the contract is that
           flipping the runtime flag restores it without a deploy — so the
           entry has to exist in the rail, gated, rather than be deleted. */
        label: "Markets",
        href: "/markets",
        flag: "markets",
        icon: <svg {...s}><path d="M3 17l6-6 4 4 8-8" /><path d="M14 7h7v7" /></svg>,
      },
    ],
  },
  {
    label: "Intelligence",
    items: [
      {
        label: "Command Center",
        href: "/command-center",
        aliases: ["Validation"],
        icon: (
          <svg {...s}>
            <rect x="6" y="6" width="12" height="12" rx="2" />
            <path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4" />
          </svg>
        ),
      },
      {
        label: "Strategy Studio",
        href: "/strategy-hub",
        aliases: ["Lab", "Backtests"],
        icon: <svg {...s}><path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 8.5 8.5 0 0 1-3.8-.9L3 21l1.9-5.2A8.4 8.4 0 1 1 21 11.5z" /></svg>,
      },
      {
        label: "Research",
        href: "/research",
        icon: <svg {...s}><circle cx="11" cy="11" r="7" /><path d="M21 21l-4.3-4.3" /></svg>,
      },
    ],
  },
  {
    label: "Pipeline",
    items: [
      {
        label: "Signal Journey",
        href: "/journey",
        aliases: ["Ideas", "Signals"],
        icon: <svg {...s}><path d="M4 6h6M14 6h6M4 12h16M4 18h6M14 18h6" /><circle cx="12" cy="6" r="2" /><circle cx="12" cy="18" r="2" /></svg>,
      },
      {
        label: "Autonomy",
        href: "/autonomy",
        icon: <svg {...s}><rect x="4" y="8" width="16" height="12" rx="2" /><path d="M12 8V4M8 14h.01M16 14h.01" /></svg>,
      },
    ],
  },
  {
    label: "Planning",
    items: [
      {
        label: "Calendar",
        href: "/calendar",
        icon: <svg {...s}><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M3 10h18M8 3v4M16 3v4" /></svg>,
      },
    ],
  },
  {
    label: "Operate",
    items: [
      {
        label: "Terminal",
        href: "/terminal",
        admin: true,
        icon: <svg {...s}><rect x="3" y="4" width="18" height="16" rx="2" /><path d="m7 9 3 3-3 3M13 15h4" /></svg>,
      },
      {
        label: "Admin",
        href: "/admin",
        admin: true,
        aliases: ["Integrations", "API keys", "Feature flags", "Branding", "Settings", "MCP"],
        icon: (
          <svg {...s}>
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1A1.7 1.7 0 0 0 8.9 19a1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1A1.7 1.7 0 0 0 5 8.9a1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9.5a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9.5a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
          </svg>
        ),
      },
    ],
  },
];

/** Routes that render without the shell (pre-auth or standalone documents). */
export const BARE_ROUTES = ["/login", "/legal"];

/** Drill-in routes reached from cards and search, never from the rail. */
export const DRILL_IN = [
  "/research/[ticker]",
  "/command-center/[id]",
  "/validation/[signalId]",
  "/mission-control/[scanId]",
];

export function visibleGroups(
  isAdmin: boolean,
  flags: Record<string, boolean> | null,
): NavGroup[] {
  return NAV.map((g) => ({
    ...g,
    items: g.items.filter(
      (it) => (!it.admin || isAdmin) && (!it.flag || Boolean(flags?.[it.flag])),
    ),
  })).filter((g) => g.items.length > 0);
}

export function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}
