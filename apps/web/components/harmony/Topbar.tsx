"use client";

import { useEffect, useState } from "react";
import Bell from "./Bell";

/* Sticky glass topbar. The rail trigger only exists below 900px (harmony.css
   hides it above), the search field is a button that opens the palette rather
   than an input, so there is exactly one search affordance in the product. */

function Clock() {
  // Rendered empty on the server: a timestamp differs between server and
  // client by definition, and a hydration mismatch here would take the whole
  // stylesheet down with it.
  const [now, setNow] = useState<string | null>(null);

  useEffect(() => {
    const fmt = () =>
      new Intl.DateTimeFormat("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
        .format(new Date())
        .replace(",", " ·");

    setNow(fmt());
    const t = setInterval(() => setNow(fmt()), 30_000);
    return () => clearInterval(t);
  }, []);

  if (!now) return null;
  return <time suppressHydrationWarning>{now} UTC{""}</time>;
}

export default function Topbar({
  onOpenRail,
  onOpenPalette,
  railOpen,
  halted,
}: {
  onOpenRail: () => void;
  onOpenPalette: () => void;
  railOpen: boolean;
  halted: boolean;
}) {
  return (
    <header className="topbar">
      <button
        type="button"
        className="topbar__trigger"
        onClick={onOpenRail}
        aria-label="Open navigation"
        aria-expanded={railOpen}
        aria-controls="rail"
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.8}
          strokeLinecap="round"
          aria-hidden="true"
        >
          <path d="M3 6h18M3 12h18M3 18h18" />
        </svg>
      </button>

      <button
        type="button"
        className="field topbar__search"
        onClick={onOpenPalette}
        aria-label="Search symbols, pages and actions"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.8}
          aria-hidden="true"
        >
          <circle cx="11" cy="11" r="7" />
          <path d="M21 21l-4.3-4.3" />
        </svg>
        <span className="topbar__search__label dim t-sm truncate">
          Search symbols, actions…
        </span>
        <span className="kbd" style={{ marginLeft: "auto" }}>
          ⌘K
        </span>
      </button>

      <span className="topbar__spacer" />

      {/* The kill switch outranks everything else in this bar. */}
      {halted ? (
        <a href="/portfolio" className="pill pill--loss" title="Kill switch engaged">
          ⛔ Trading halted
        </a>
      ) : null}

      <span className="topbar__meta topbar__meta--optional">
        <Clock />
      </span>

      <Bell />
    </header>
  );
}
