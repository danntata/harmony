"use client";

import { useEffect, useRef } from "react";
import { isActive, visibleGroups } from "./nav-config";

/* The left rail. Sticky and permanent above 900px; an off-canvas drawer below
   it, where it becomes a modal surface and therefore traps focus and closes on
   Escape. `data-open` drives the transform — harmony.css owns the animation. */

export default function Rail({
  pathname,
  isAdmin,
  flags,
  open,
  onClose,
  onOpenPalette,
  brandName,
  userLabel,
  userRole,
  unread,
}: {
  pathname: string;
  isAdmin: boolean;
  flags: Record<string, boolean> | null;
  open: boolean;
  onClose: () => void;
  onOpenPalette: () => void;
  brandName: string;
  userLabel: string;
  userRole: string;
  unread?: number;
}) {
  const railRef = useRef<HTMLElement | null>(null);
  const groups = visibleGroups(isAdmin, flags);

  // Drawer semantics apply only while it is actually a drawer.
  useEffect(() => {
    if (!open) return;

    const node = railRef.current;
    const selector =
      'a[href], button:not([disabled]), input, [tabindex]:not([tabindex="-1"])';
    const first = node?.querySelector<HTMLElement>(selector);
    first?.focus();

    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key !== "Tab" || !node) return;
      const f = Array.from(node.querySelectorAll<HTMLElement>(selector)).filter(
        (el) => el.offsetParent !== null,
      );
      if (f.length === 0) return;
      const firstEl = f[0];
      const lastEl = f[f.length - 1];
      if (e.shiftKey && document.activeElement === firstEl) {
        e.preventDefault();
        lastEl.focus();
      } else if (!e.shiftKey && document.activeElement === lastEl) {
        e.preventDefault();
        firstEl.focus();
      }
    }

    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <>
      <aside
        id="rail"
        ref={railRef}
        className="rail"
        data-open={open ? "true" : "false"}
      >
        <div className="rail__brand">
          <span className="rail__mark" aria-hidden="true">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
              <path d="M12 3 18 12 12 21 6 12Z" />
            </svg>
          </span>
          <span className="rail__name">{brandName}</span>
        </div>

        <nav className="rail__nav" aria-label="Primary">
          {groups.map((group) => {
            const gid = `nav-${group.label.toLowerCase().replace(/\s+/g, "-")}`;
            return (
              <div key={group.label}>
                <p className="rail__group-label" id={gid}>
                  {group.label}
                </p>
                <ul aria-labelledby={gid}>
                  {group.items.map((item) => {
                    const current = isActive(pathname, item.href);
                    return (
                      <li key={item.href}>
                        <a
                          className="rail__link"
                          href={item.href}
                          aria-current={current ? "page" : undefined}
                          onClick={onClose}
                        >
                          {item.icon}
                          {item.label}
                          {item.href === "/journey" && unread ? (
                            <span className="rail__badge">{unread}</span>
                          ) : null}
                        </a>
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </nav>

        <div className="rail__foot">
          <button type="button" className="rail__link" onClick={onOpenPalette}>
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={1.7}
              strokeLinecap="round"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="M21 21l-4.3-4.3" />
            </svg>
            Search
            <span className="kbd" style={{ marginLeft: "auto" }}>
              ⌘K
            </span>
          </button>

          <div className="row gap-2" style={{ padding: "0 var(--sp-3)" }}>
            <span className="msg__avatar" aria-hidden="true">
              {userLabel.slice(0, 1).toUpperCase()}
            </span>
            <span className="col" style={{ minWidth: 0 }}>
              <span className="t-sm w-600 truncate">{userLabel}</span>
              <span className="label" style={{ letterSpacing: ".06em" }}>
                {userRole}
              </span>
            </span>
          </div>
        </div>
      </aside>

      {/* Scrim exists only while the drawer is open, so it can never swallow
          clicks on the desktop layout. */}
      {open ? (
        <div className="rail-scrim" onClick={onClose} aria-hidden="true" />
      ) : null}
    </>
  );
}
