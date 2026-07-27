"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch, getToken } from "../../lib/auth";
import { relTime, shortDate } from "../../lib/format";

/* Calendar — what is coming, and what expires.

   Reinstated after PS-B retired it: the mockup makes a calendar first-class,
   and a branded one we own beats an iframe. Two real sources feed it — the
   earnings calendar, and the expiry of live signals (an idea that ages out
   unactioned is a date the principal genuinely needs). */

type Earnings = {
  available: boolean;
  watchlist: { ticker: string; name: string; report_date: string }[];
  upcoming: { ticker: string; name: string; report_date: string }[];
};

type Idea = {
  id: string; ticker: string; direction: string; timeframe: string;
  expires_at: string | null; status: string;
};

type Ev = {
  date: string;            // YYYY-MM-DD
  kind: "earnings" | "expiry";
  label: string;
  href: string;
  watched?: boolean;
};

const DAYNAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(
    d.getDate(),
  ).padStart(2, "0")}`;
}

/** Monday-first grid covering the whole month plus padding days. */
function monthGrid(year: number, month: number): Date[] {
  const first = new Date(year, month, 1);
  const startOffset = (first.getDay() + 6) % 7; // Sun=0 → Mon-first
  const start = new Date(year, month, 1 - startOffset);
  return Array.from({ length: 42 }, (_, i) => {
    const d = new Date(start);
    d.setDate(start.getDate() + i);
    return d;
  });
}

export default function CalendarPage() {
  const router = useRouter();
  const [earnings, setEarnings] = useState<Earnings | null>(null);
  const [ideas, setIdeas] = useState<Idea[] | null>(null);
  const [cursor, setCursor] = useState(() => {
    const n = new Date();
    return { y: n.getFullYear(), m: n.getMonth() };
  });

  const load = useCallback(() => {
    authFetch("/v1/markets")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setEarnings(d?.earnings ?? null))
      .catch(() => {});
    authFetch("/v1/ideas?status=active&limit=200")
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((d) => setIdeas(d.items ?? []))
      .catch(() => setIdeas([]));
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  const events = useMemo<Ev[]>(() => {
    const out: Ev[] = [];
    const watched = new Set((earnings?.watchlist ?? []).map((e) => e.ticker));
    for (const e of [...(earnings?.watchlist ?? []), ...(earnings?.upcoming ?? [])]) {
      if (out.some((o) => o.kind === "earnings" && o.label === e.ticker && o.date === e.report_date)) continue;
      out.push({
        date: e.report_date, kind: "earnings", label: e.ticker,
        href: `/research/${e.ticker}`, watched: watched.has(e.ticker),
      });
    }
    for (const i of ideas ?? []) {
      if (!i.expires_at) continue;
      const d = new Date(i.expires_at);
      if (Number.isNaN(d.getTime())) continue;
      out.push({
        date: iso(d), kind: "expiry",
        label: `${i.ticker} expires`, href: `/validation/${i.id}`,
      });
    }
    return out;
  }, [earnings, ideas]);

  const byDate = useMemo(() => {
    const m = new Map<string, Ev[]>();
    for (const e of events) {
      const list = m.get(e.date) ?? [];
      list.push(e);
      m.set(e.date, list);
    }
    return m;
  }, [events]);

  const grid = monthGrid(cursor.y, cursor.m);
  const todayIso = iso(new Date());
  const monthLabel = new Intl.DateTimeFormat("en-GB", {
    month: "long", year: "numeric",
  }).format(new Date(cursor.y, cursor.m, 1));

  const upcoming = [...events]
    .filter((e) => e.date >= todayIso)
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 10);

  function shift(by: number) {
    setCursor((c) => {
      const d = new Date(c.y, c.m + by, 1);
      return { y: d.getFullYear(), m: d.getMonth() };
    });
  }

  return (
    <>
      <div className="page-head">
        <div>
          <p className="label">Planning</p>
          <h1 className="page-head__title mt-1">Calendar</h1>
          <p className="page-head__sub">
            Scheduled catalysts and the dates your live ideas run out.
          </p>
        </div>
        <div className="page-head__actions">
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => shift(-1)}>
            ← Prev
          </button>
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() => {
              const n = new Date();
              setCursor({ y: n.getFullYear(), m: n.getMonth() });
            }}
          >
            Today
          </button>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => shift(1)}>
            Next →
          </button>
        </div>
      </div>

      <section className="grid g-12" aria-labelledby="cal-h">
        <div className="card card--flush col-8 matte">
          <div className="card__head">
            <h2 className="card__title" id="cal-h">{monthLabel}</h2>
            <div className="row gap-3">
              <span className="t-2xs dim">
                <span className="pill pill--accent">Earnings</span>
              </span>
              <span className="t-2xs dim">
                <span className="pill pill--warn">Expiry</span>
              </span>
            </div>
          </div>

          <div className="cal" style={{ padding: "0 var(--sp-4) var(--sp-4)" }}>
            <div className="cal__head">
              {DAYNAMES.map((d) => (
                <span className="cal__dayname" key={d}>{d}</span>
              ))}
            </div>
            <div className="cal__grid">
              {grid.map((d) => {
                const key = iso(d);
                const inMonth = d.getMonth() === cursor.m;
                const evs = byDate.get(key) ?? [];
                return (
                  <div
                    key={key}
                    className={`cal__cell ${inMonth ? "" : "cal__cell--muted"} ${
                      key === todayIso ? "cal__cell--today" : ""
                    }`}
                  >
                    <span className="cal__date">{d.getDate()}</span>
                    {evs.slice(0, 3).map((e, i) => (
                      <a
                        key={`${e.label}-${i}`}
                        href={e.href}
                        className={`cal__event ${
                          e.kind === "earnings" ? "cal__event--earnings" : "cal__event--strategy"
                        }`}
                        title={e.label}
                      >
                        {e.label}
                      </a>
                    ))}
                    {evs.length > 3 ? (
                      <span className="t-2xs dim">+{evs.length - 3} more</span>
                    ) : null}
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        <div className="col-4 col gap-4">
          <div className="card">
            <div className="card__head">
              <h2 className="card__title">Next up</h2>
              <span className="t-2xs dim">{upcoming.length}</span>
            </div>
            {upcoming.length ? (
              <ul className="col list-scroll">
                {upcoming.map((e, i) => (
                  <li
                    key={`${e.date}-${e.label}-${i}`}
                    className="row gap-3 row--between"
                    style={{ padding: "var(--sp-2) 0", borderTop: "1px solid var(--border-subtle)" }}
                  >
                    <a href={e.href} className="mono w-600 truncate">{e.label}</a>
                    <span className={`pill pill--${e.kind === "earnings" ? "accent" : "warn"}`}>
                      {e.kind}
                    </span>
                    <span className="mono t-xs nowrap">{shortDate(e.date)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="empty">
                <p className="empty__title">Nothing scheduled</p>
                <p className="empty__body">
                  {earnings && !earnings.available
                    ? "The earnings provider is rate-limited or unconfigured, so only signal expiries are shown."
                    : "Catalysts and idea expiries will appear here."}
                </p>
              </div>
            )}
          </div>

          {earnings && !earnings.available ? (
            <div className="card card--inset">
              <p className="label">Earnings feed unavailable</p>
              <p className="t-sm muted mt-2">
                The market-data provider returned no usable rows — usually a
                free-tier rate limit. It refreshes daily; signal expiries are
                unaffected.
              </p>
              <a className="btn btn--ghost btn--sm mt-3" href="/admin">
                Check the key
              </a>
            </div>
          ) : null}
        </div>
      </section>
    </>
  );
}
