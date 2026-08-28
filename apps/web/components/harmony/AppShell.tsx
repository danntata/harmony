"use client";

import { useCallback, useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { useFlags } from "../../lib/flags";
import { BrandNameProvider } from "../../lib/brand-name";
import { BARE_ROUTES } from "./nav-config";
import CommandPalette from "./CommandPalette";
import Rail from "./Rail";
import Topbar from "./Topbar";

/* The application shell: rail + topbar + page frame. Owns the small amount of
   cross-surface state the chrome needs (who you are, what is flagged on,
   whether the kill switch is engaged) so no page has to fetch it again.

   Pre-auth and standalone documents render bare — a login screen wrapped in
   navigation it cannot use is a dead end. */

export default function AppShell({
  children,
  brandName,
  disclaimer,
}: {
  children: React.ReactNode;
  brandName: string;
  disclaimer: React.ReactNode;
}) {
  const pathname = usePathname() ?? "/";
  const flags = useFlags();

  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("Member");
  const [halted, setHalted] = useState(false);
  const [railOpen, setRailOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const bare = BARE_ROUTES.some((r) => pathname.startsWith(r));

  useEffect(() => {
    const has = Boolean(getToken());
    setSignedIn(has);
    if (!has) return;

    authFetch("/v1/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((me) => {
        if (!me) return;
        setIsAdmin(["admin", "super_admin"].includes(me.role));
        setEmail(me.email ?? "");
        setRole(me.role === "super_admin" ? "Principal" : me.role ?? "Member");
      })
      .catch(() => {});

    const poll = () =>
      authFetch("/v1/execution/status")
        .then((r) => (r.ok ? r.json() : null))
        .then((sx) => setHalted(Boolean(sx?.enabled && sx?.halted)))
        .catch(() => {});
    poll();
    const t = setInterval(poll, 60_000);
    return () => clearInterval(t);
  }, [pathname]);

  // ⌘K / Ctrl-K anywhere.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Close the drawer when the viewport grows past the breakpoint, so a resize
  // can never leave an invisible focus trap armed.
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 900px)");
    const onChange = () => mq.matches && setRailOpen(false);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const closeRail = useCallback(() => setRailOpen(false), []);
  const openPalette = useCallback(() => {
    setRailOpen(false);
    setPaletteOpen(true);
  }, []);

  // Render bare until we know: flashing a full shell at a signed-out visitor
  // and then tearing it down is worse than a beat of plain content.
  if (bare || signedIn === false) {
    return (
      <BrandNameProvider value={brandName}>
        <div className="shell-bare">
          <main id="main" className="page">
            {children}
          </main>
          <footer className="foot">{disclaimer}</footer>
        </div>
      </BrandNameProvider>
    );
  }

  if (signedIn === null) {
    return (
      <main id="main" className="page" aria-busy="true">
        {children}
      </main>
    );
  }

  return (
    <BrandNameProvider value={brandName}>
      <div className="app">
      <Rail
        pathname={pathname}
        isAdmin={isAdmin}
        flags={flags}
        open={railOpen}
        onClose={closeRail}
        onOpenPalette={openPalette}
        brandName={brandName}
        userLabel={email || "Account"}
        userRole={role}
      />

      <div className="main">
        <Topbar
          onOpenRail={() => setRailOpen((v) => !v)}
          onOpenPalette={openPalette}
          railOpen={railOpen}
          halted={halted}
        />

        <main id="main" className="page">
          {children}
        </main>

        <footer className="foot">{disclaimer}</footer>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        isAdmin={isAdmin}
        flags={flags}
      />
      </div>
    </BrandNameProvider>
  );
}
