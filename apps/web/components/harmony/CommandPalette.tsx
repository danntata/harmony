"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch } from "../../lib/auth";
import { visibleGroups } from "./nav-config";

/* ⌘K. Reads its destinations from nav-config, so the rail and the palette can
   never disagree about what exists. Alias-aware ("gold h4" → XAUUSD, 4h) and
   able to launch an analysis in one action.

   It never performs a destructive action directly — launching an analysis is
   research on a demo book, and anything that stages an order routes to the
   confirmation sheet instead. */

type Props = {
  open: boolean;
  onClose: () => void;
  isAdmin: boolean;
  flags: Record<string, boolean> | null;
};

const ALIASES: Record<string, string> = {
  gold: "XAUUSD", xau: "XAUUSD",
  silver: "XAGUSD", xag: "XAGUSD",
  oil: "WTICOUSD", wti: "WTICOUSD", crude: "WTICOUSD",
  bitcoin: "BTCUSD", btc: "BTCUSD",
  ethereum: "ETHUSD", eth: "ETHUSD",
  euro: "EURUSD", eur: "EURUSD",
  pound: "GBPUSD", gbp: "GBPUSD", cable: "GBPUSD",
  yen: "USDJPY", jpy: "USDJPY",
  sp500: "SPX", spx: "SPX", spy: "SPY",
  nasdaq: "NDX", ndx: "NDX", dow: "DJI",
};

const TF: Record<string, string> = {
  m15: "15m", "15m": "15m", "15": "15m",
  h1: "1h", "1h": "1h", hourly: "1h",
  h4: "4h", "4h": "4h",
  d1: "1d", "1d": "1d", daily: "1d", day: "1d",
};
const TF_LABEL: Record<string, string> = { "15m": "M15", "1h": "H1", "4h": "H4", "1d": "D1" };

type Recent = { label: string; href: string };

function loadRecents(): Recent[] {
  try {
    return JSON.parse(localStorage.getItem("harmony.palette.recent") || "[]");
  } catch {
    return [];
  }
}
function pushRecent(r: Recent) {
  const cur = loadRecents().filter((x) => x.href !== r.href);
  localStorage.setItem("harmony.palette.recent", JSON.stringify([r, ...cur].slice(0, 5)));
}

function fuzzy(needle: string, hay: string): boolean {
  const n = needle.toLowerCase();
  const h = hay.toLowerCase();
  if (h.includes(n)) return true;
  let i = 0;
  for (const ch of h) if (ch === n[i]) i++;
  return i === n.length;
}

/* Decide whether a query is plausibly an instrument.

   Being liberal here is worse than being strict: offering "Launch analysis ·
   CALENDAR" when someone types a page name is noise at best, and at worst it
   is one keystroke from spending an LLM run on a ticker that does not exist.
   So a launch is offered only for a known alias, an explicit timeframe, or a
   short ticker-shaped token that is not simply the name of a page. */
function parseSymbol(
  q: string,
  pageLabels: string[],
): { symbol: string; tf: string; tfLabel: string } | null {
  const parts = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!parts.length) return null;

  let tf = "1d";
  let explicitTf = false;
  const symTokens: string[] = [];
  for (const p of parts) {
    if (TF[p]) {
      tf = TF[p];
      explicitTf = true;
    } else symTokens.push(p);
  }
  if (!symTokens.length) return null;

  const raw = symTokens.join("");
  const isAlias = Boolean(ALIASES[raw]);
  const symbol = ALIASES[raw] || raw.toUpperCase();
  if (!/^[A-Z0-9.]{1,20}$/.test(symbol)) return null;

  // A page by this name is a page, not a ticker.
  const namesAPage = pageLabels.some((l) => l.toLowerCase() === raw);
  if (namesAPage && !explicitTf) return null;

  const tickerShaped = /^[A-Z0-9.]{2,8}$/.test(symbol);
  if (!isAlias && !explicitTf && !tickerShaped) return null;

  return { symbol, tf, tfLabel: TF_LABEL[tf] };
}

type Row = { key: string; label: string; hint: string; group: string; run: () => void };

export default function CommandPalette({ open, onClose, isAdmin, flags }: Props) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const [busy, setBusy] = useState(false);
  const [recents, setRecents] = useState<Recent[]>([]);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const restoreTo = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (open) {
      restoreTo.current = document.activeElement as HTMLElement;
      setQ("");
      setSel(0);
      setRecents(loadRecents());
      requestAnimationFrame(() => inputRef.current?.focus());
    } else {
      restoreTo.current?.focus?.();
    }
  }, [open]);

  useEffect(() => setSel(0), [q]);

  const pages = useMemo(() => {
    const out: { label: string; href: string; group: string }[] = [];
    for (const g of visibleGroups(isAdmin, flags)) {
      for (const it of g.items) {
        out.push({ label: it.label, href: it.href, group: g.label });
        for (const a of it.aliases ?? []) {
          out.push({ label: a, href: it.href, group: `${g.label} · in ${it.label}` });
        }
      }
    }
    return out;
  }, [isAdmin, flags]);

  const rows: Row[] = useMemo(() => {
    const out: Row[] = [];
    const sym = parseSymbol(q, pages.map((p) => p.label));

    if (sym) {
      out.push({
        key: "launch",
        group: "Actions",
        label: `Launch analysis · ${sym.symbol} ${sym.tfLabel}`,
        hint: "↵ run the pipeline",
        run: async () => {
          if (busy) return;
          setBusy(true);
          try {
            const res = await authFetch("/v1/analyses", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ ticker: sym.symbol, timeframe: sym.tf }),
            });
            if (!res.ok) throw new Error(String(res.status));
            const { id } = await res.json();
            onClose();
            router.push(`/command-center/${id}`);
          } catch {
            setBusy(false);
          }
        },
      });
      out.push({
        key: "research",
        group: "Actions",
        label: `Open research · ${sym.symbol}`,
        hint: "instrument",
        run: () => {
          pushRecent({ label: sym.symbol, href: `/research/${sym.symbol}` });
          onClose();
          router.push(`/research/${sym.symbol}`);
        },
      });
    }

    for (const p of pages) {
      if (!q.trim() || fuzzy(q, p.label) || fuzzy(q, p.group)) {
        out.push({
          key: `page:${p.href}:${p.label}`,
          group: p.group,
          label: p.label,
          hint: "",
          run: () => {
            pushRecent({ label: p.label, href: p.href });
            onClose();
            router.push(p.href);
          },
        });
      }
    }
    return out;
  }, [q, pages, busy, onClose, router]);

  const visible: Row[] =
    !q.trim() && recents.length
      ? [
          ...recents.map((r) => ({
            key: `recent:${r.href}`,
            group: "Recent",
            label: r.label,
            hint: "",
            run: () => {
              onClose();
              router.push(r.href);
            },
          })),
          ...rows,
        ]
      : rows;

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setSel((s) => Math.min(s + 1, visible.length - 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSel((s) => Math.max(s - 1, 0));
      } else if (e.key === "Enter") {
        e.preventDefault();
        visible[sel]?.run();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, visible, sel, onClose]);

  if (!open) return null;

  // Group consecutive rows under their group heading.
  const grouped: { group: string; rows: { row: Row; i: number }[] }[] = [];
  visible.forEach((row, i) => {
    const last = grouped[grouped.length - 1];
    if (last && last.group === row.group) last.rows.push({ row, i });
    else grouped.push({ group: row.group, rows: [{ row, i }] });
  });

  return (
    <div className="palette-backdrop" onClick={onClose}>
      <div
        className="palette"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="palette__search">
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
          <input
            ref={inputRef}
            className="palette__input"
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search symbols, pages, actions…"
            aria-label="Search symbols, pages and actions"
            autoComplete="off"
            spellCheck={false}
          />
          <span className="kbd">Esc</span>
        </div>

        <div className="palette__results">
          {visible.length === 0 ? (
            <p className="palette__empty">
              Nothing matches. Try a page name, or a symbol like “gold h4”.
            </p>
          ) : (
            /* Key on the group's first row index, not its name: a group label
               can legitimately recur non-consecutively (an alias re-enters
               "Intelligence" after "Actions"). Keying by name alone collided,
               and React's duplicate-key recovery kept stale rows on screen —
               which pushed the symbol action below the page list. */
            grouped.map((g) => (
              <div key={`${g.group}-${g.rows[0].i}`}>
                <p className="palette__group">{g.group}</p>
                {g.rows.map(({ row, i }) => (
                  <button
                    key={row.key}
                    type="button"
                    className="palette__item"
                    aria-selected={i === sel}
                    data-active={i === sel ? "true" : undefined}
                    onMouseEnter={() => setSel(i)}
                    onClick={() => row.run()}
                  >
                    <span className="truncate">{row.label}</span>
                    {row.hint ? (
                      <span className="palette__hint">{row.hint}</span>
                    ) : null}
                  </button>
                ))}
              </div>
            ))
          )}
        </div>

        <div className="palette__foot">
          <span className="t-2xs dim">
            <span className="kbd">↑</span> <span className="kbd">↓</span> to move ·{" "}
            <span className="kbd">↵</span> to open
          </span>
        </div>
      </div>
    </div>
  );
}
