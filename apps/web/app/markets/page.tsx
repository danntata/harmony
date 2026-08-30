"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { getToken } from "../../lib/auth";

/**
 * PS-B retired this surface: sector heatmaps, breadth, the economic calendar
 * and news live in the operator Terminal (Fincept), which does them richer and
 * for free.
 *
 * Bug-log item F: the rich view below the pointer was the last Tailwind markup
 * in the app. No stylesheet imports Tailwind, so every utility class on it was
 * a dead string — including the ones on the pointer, which is what /markets
 * actually serves. The route answers 200 whether or not the flag is on, so the
 * broken surface was reachable by URL, not merely hypothetical.
 *
 * The rich view is gone rather than ported: it duplicated what the Terminal
 * already does. The `markets` flag therefore governs the rail entry only —
 * there is no longer a richer page for it to reveal, and this pointer renders
 * either way.
 */
export default function MarketsPage() {
  const router = useRouter();

  useEffect(() => {
    if (!getToken()) router.push("/login");
  }, [router]);

  return (
    <div className="empty" style={{ padding: "var(--sp-8)" }}>
      <p className="empty__title">Market overview moved to the Terminal</p>
      <p className="empty__body">
        Sector heatmaps, breadth, the economic calendar, and news now live in
        the operator Terminal, which does them richer and for free. Harmony
        stays focused on the analysis → validation → execution pipeline.
      </p>
      <a className="btn btn--secondary" href="/terminal">
        Open the Terminal
      </a>
    </div>
  );
}
