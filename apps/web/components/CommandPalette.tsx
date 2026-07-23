"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { authFetch } from "../lib/auth";

// PS-C ⌘K palette: fuzzy-jump to any page, open an instrument's research, or
// launch an analysis in one action ("gold h4" → XAUUSD-H4 launch). Alias-aware,
// recent-aware. Reaches every nav group.

type Props = {
  open: boolean;
  onClose: () => void;
  isAdmin: boolean;
  flags: Record<string, boolean> | null;
};

type PageDest = { label: string; href: string; group: string; admin?: boolean; flag?: string };

const PAGES: PageDest[] = [
  { label: "Dashboard", href: "/", group: "Trade Desk" },
  { label: "Ideas", href: "/ideas", group: "Trade Desk" },
  { label: "Portfolio", href: "/portfolio", group: "Trade Desk" },
  { label: "Watchlist", href: "/watchlist", group: "Trade Desk" },
  { label: "Journey", href: "/journey", group: "Pipeline" },
  { label: "Autonomy", href: "/autonomy", group: "Pipeline" },
  { label: "Strategy Hub", href: "/strategy-hub", group: "Research" },
  { label: "Lab", href: "/lab", group: "Research" },
  { label: "Performance", href: "/performance", group: "Insight" },
  { label: "Shadow", href: "/shadow", group: "Insight" },
  { label: "Markets", href: "/markets", group: "Insight", flag: "markets" },
  { label: "Terminal", href: "/terminal", group: "Terminal", admin: true },
  { label: "Admin", href: "/admin", group: "Operate", admin: true },
  { label: "Notifications", href: "/settings/notifications", group: "Operate" },
  { label: "Security", href: "/settings/security", group: "Operate" },
];

// alias → canonical symbol. Keeps the palette speaking human ("gold", "oil").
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
  nasdaq: "NDX", ndx: "NDX",
  dow: "DJI",
};

const TF: Record<string, string> = {
  m15: "15m", "15m": "15m", "15": "15m",
  h1: "1h", "1h": "1h", hourly: "1h",
  h4: "4h", "4h": "4h",
  d1: "1d", "1d": "1d", daily: "1d", day: "1d",
};
const TF_LABEL: Record<string, string> = { "15m": "M15", "1h": "H1", "4h": "H4", "1d": "D1" };

type Recent = { label: string; kind: "page" | "symbol"; value: string };

function loadRecents(): Recent[] {
  try {
    return JSON.parse(localStorage.getItem("harmony.palette.recent") || "[]");
  } catch {
    return [];
  }
}
function pushRecent(r: Recent) {
  const cur = loadRecents().filter((x) => !(x.kind === r.kind && x.value === r.value));
  localStorage.setItem("harmony.palette.recent", JSON.stringify([r, ...cur].slice(0, 6)));
}

function fuzzy(needle: string, hay: string): boolean {
  const n = needle.toLowerCase();
  const h = hay.toLowerCase();
  if (h.includes(n)) return true;
  let i = 0;
  for (const ch of h) if (ch === n[i]) i++;
  return i === n.length;
}

/** Parse "gold h4" / "xauusd 4h" / "nvda" → { symbol, timeframe } */
function parseSymbol(q: string): { symbol: string; tf: string; tfLabel: string } | null {
  const parts = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return null;
  let tf = "1d";
  let tfLabel = "D1";
  const symTokens: string[] = [];
  for (const p of parts) {
    if (TF[p]) {
      tf = TF[p];
      tfLabel = TF_LABEL[tf];
    } else {
      symTokens.push(p);
    }
  }
  if (symTokens.length === 0) return null;
  const raw = symTokens.join("");
  const symbol = ALIASES[raw] || raw.toUpperCase();
  // only treat as a symbol if it looks like a ticker (letters, 1–20 chars)
  if (!/^[A-Z0-9.]{1,20}$/.test(symbol)) return null;
  return { symbol, tf, tfLabel };
}

export default function CommandPalette({ open, onClose, isAdmin, flags }: Props) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const [recents, setRecents] = useState<Recent[]>([]);

  useEffect(() => {
    if (open) {
      setQ("");
      setSel(0);
      setRecents(loadRecents());
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const pages = useMemo(
    () => PAGES.filter((p) => (!p.admin || isAdmin) && (!p.flag || flags?.[p.flag])),
    [isAdmin, flags],
  );

  type Row = { key: string; label: string; hint: string; run: () => void };

  const rows: Row[] = useMemo(() => {
    const out: Row[] = [];
    const sym = parseSymbol(q);

    if (sym) {
      out.push({
        key: "launch",
        label: `Launch analysis: ${sym.symbol} ${sym.tfLabel}`,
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
            pushRecent({ label: `${sym.symbol} ${sym.tfLabel}`, kind: "symbol", value: `${sym.symbol} ${sym.tf}` });
            onClose();
            router.push(`/command-center/${id}`);
          } catch {
            setBusy(false);
          }
        },
      });
      out.push({
        key: "research",
        label: `Open research: ${sym.symbol}`,
        hint: "instrument page",
        run: () => {
          pushRecent({ label: sym.symbol, kind: "symbol", value: sym.symbol });
          onClose();
          router.push(`/research/${sym.symbol}`);
        },
      });
    }

    for (const p of pages) {
      if (!q.trim() || fuzzy(q, p.label) || fuzzy(q, p.group)) {
        out.push({
          key: `page:${p.href}`,
          label: p.label,
          hint: p.group,
          run: () => {
            pushRecent({ label: p.label, kind: "page", value: p.href });
            onClose();
            router.push(p.href);
          },
        });
      }
    }
    return out;
  }, [q, pages, busy, onClose, router]);

  // empty query → show recents above all pages
  const showRecents = !q.trim() && recents.length > 0;

  useEffect(() => {
    setSel(0);
  }, [q]);

  if (!open) return null;

  const visible: Row[] = showRecents
    ? [
        ...recents.map((r) => ({
          key: `recent:${r.kind}:${r.value}`,
          label: r.label,
          hint: r.kind === "symbol" ? "recent · ↵ research" : "recent",
          run: () => {
            onClose();
            if (r.kind === "page") router.push(r.value);
            else router.push(`/research/${r.value.split(" ")[0]}`);
          },
        })),
        ...rows,
      ]
    : rows;

  function onKey(e: React.KeyboardEvent) {
    if (e.key === "Escape") return onClose();
    if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, visible.length - 1)); }
    if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
    if (e.key === "Enter") { e.preventDefault(); visible[sel]?.run(); }
  }

  return (
    <div
      className="fixed inset-0 z-[100] flex items-start justify-center px-4 pt-[12vh]"
      style={{ background: "color-mix(in srgb, black 45%, transparent)" }}
      onClick={onClose}
    >
      <div
        className="glass w-full max-w-lg overflow-hidden rounded-2xl"
        style={{ border: "1px solid var(--border)" }}
        onClick={(e) => e.stopPropagation()}
      >
        <input
          ref={inputRef}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={onKey}
          placeholder="Jump to a page, open an instrument, or launch (e.g. “gold h4”)…"
          className="w-full bg-transparent px-4 py-3 text-sm outline-none"
          style={{ color: "var(--ink)", borderBottom: "1px solid var(--border)" }}
        />
        <div className="max-h-[50vh] overflow-y-auto p-1">
          {showRecents && (
            <div className="px-3 pt-2 text-[10px] font-semibold uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
              Recent
            </div>
          )}
          {visible.length === 0 && (
            <div className="px-3 py-4 text-sm" style={{ color: "var(--ink-3)" }}>
              No matches. Try a page name or a symbol like “gold h4”.
            </div>
          )}
          {visible.map((r, i) => (
            <button
              key={r.key}
              type="button"
              onMouseEnter={() => setSel(i)}
              onClick={() => r.run()}
              className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-sm"
              style={{
                background: i === sel ? "color-mix(in srgb, var(--steel) 16%, transparent)" : "transparent",
                color: "var(--ink)",
              }}
            >
              <span>{r.label}</span>
              <span className="ml-3 text-[10px]" style={{ color: "var(--ink-3)" }}>{r.hint}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
