"use client";

import { useEffect, useState } from "react";

// Mirror of harmony_core.timeframes.SESSIONS_UTC (DST-naive, documented)
const SESSIONS: [string, number, number][] = [
  ["Sydney", 21, 6],
  ["Tokyo", 0, 9],
  ["London", 7, 16],
  ["New York", 12, 21],
];

function fxOpen(d: Date): boolean {
  const wd = d.getUTCDay(); // 0=Sun
  const hr = d.getUTCHours();
  if (wd === 6) return false; // Saturday
  if (wd === 5 && hr >= 22) return false; // Friday post-close
  if (wd === 0 && hr < 22) return false; // Sunday pre-open
  return true;
}

export default function SessionClock() {
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(t);
  }, []);

  if (!now) return null;
  const open = fxOpen(now);
  const hr = now.getUTCHours();

  return (
    <div className="glass flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 text-xs">
      <span className="font-semibold uppercase tracking-widest text-[10px]" style={{ color: "var(--ink-3)" }}>
        FX sessions
      </span>
      {SESSIONS.map(([name, o, c]) => {
        const active = open && (o < c ? hr >= o && hr < c : hr >= o || hr < c);
        return (
          <span key={name} className="flex items-center gap-1.5">
            <span
              className="inline-block h-1.5 w-1.5 rounded-full"
              style={{ background: active ? "var(--gain)" : "var(--border)" }}
            />
            <span style={{ color: active ? "var(--ink)" : "var(--ink-3)" }}>{name}</span>
          </span>
        );
      })}
      <span className="ml-auto font-mono" style={{ color: open ? "var(--gain)" : "var(--loss)" }}>
        {open ? "market open" : "FX closed (weekend)"} · {now.toISOString().slice(11, 16)} UTC
      </span>
    </div>
  );
}
