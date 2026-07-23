"use client";

import { useEffect, useState } from "react";
import { API } from "./auth";

/** PS-B feature flags, read from the public theme endpoint (unauth). A retired
 *  surface (e.g. markets) is hidden from nav and its route serves a pointer. */
export function useFlags(): Record<string, boolean> | null {
  const [flags, setFlags] = useState<Record<string, boolean> | null>(null);
  useEffect(() => {
    fetch(`${API}/v1/public/theme`)
      .then((r) => r.json())
      .then((d) => setFlags(d.feature_flags ?? {}))
      .catch(() => setFlags({}));
  }, []);
  return flags;
}
