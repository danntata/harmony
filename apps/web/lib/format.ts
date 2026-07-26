/* Formatting shared across surfaces. Figures a principal acts on must read
   the same everywhere, so the rules live here rather than in each page. */

export function money(v: number | null | undefined, opts: { compact?: boolean } = {}): string {
  if (v == null || Number.isNaN(v)) return "—";
  if (opts.compact && Math.abs(v) >= 1_000_000) {
    return `$${(v / 1_000_000).toFixed(2)}M`;
  }
  if (opts.compact && Math.abs(v) >= 10_000) {
    return `$${(v / 1_000).toFixed(1)}k`;
  }
  return v.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  });
}

export function signedMoney(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${v >= 0 ? "+" : "−"}${money(Math.abs(v))}`;
}

export function pct(v: number | null | undefined, digits = 2): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(digits)}%`;
}

/** Instrument prices need more precision than money — FX quotes to 5dp. */
export function price(v: number | null | undefined, assetClass?: string): string {
  if (v == null || Number.isNaN(v)) return "—";
  const digits = assetClass === "fx" ? 5 : Math.abs(v) < 10 ? 4 : 2;
  return v.toFixed(digits);
}

/* Dates arrive from vendor feeds as well as from our own database, and a
   vendor can and does send something unparseable. Intl throws a RangeError on
   an invalid Date, which would take down the whole surface — so every date
   helper resolves to a real Date or returns an em dash. */
function safeDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function relTime(iso: string | null | undefined): string {
  const d = safeDate(iso);
  if (!d) return "—";
  const ms = Date.now() - d.getTime();
  if (ms < 0) {
    const f = Math.abs(ms);
    if (f < 36e5) return `in ${Math.max(1, Math.round(f / 6e4))}m`;
    if (f < 864e5) return `in ${Math.round(f / 36e5)}h`;
    return `in ${Math.round(f / 864e5)}d`;
  }
  if (ms < 6e4) return "just now";
  if (ms < 36e5) return `${Math.round(ms / 6e4)}m ago`;
  if (ms < 864e5) return `${Math.round(ms / 36e5)}h ago`;
  return `${Math.round(ms / 864e5)}d ago`;
}

export function shortDate(iso: string | null | undefined): string {
  const d = safeDate(iso);
  if (!d) return "—";
  return new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short" }).format(d);
}

/** Direction → the tone token pair. Never colour alone; pair with the label. */
export function tone(direction?: string | null): "gain" | "loss" | "" {
  if (direction === "buy") return "gain";
  if (direction === "sell") return "loss";
  return "";
}
