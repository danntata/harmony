/* Tearsheet maths, derived from the backtest's own equity curve.

   Nothing here invents a figure: CAGR, Sharpe and the monthly grid are all
   computed from `result.equity_curve`, which the simulator already returns.
   Kept in one place so the Studio and the Lab cannot disagree about what
   "Sharpe" means on this desk. */

export type Point = { date: string; value: number };

const DAY_MS = 86_400_000;
/** Trading days, not calendar days — the curve is sampled daily but returns
    are only meaningful against the ~252-day convention. */
const PERIODS_PER_YEAR = 252;

export function cleanCurve(raw: unknown): Point[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter(
      (p): p is Point =>
        !!p && typeof p === "object" &&
        typeof (p as Point).date === "string" &&
        Number.isFinite(Number((p as Point).value)),
    )
    .map((p) => ({ date: p.date, value: Number(p.value) }));
}

/** Compound annual growth rate, as a percentage. */
export function cagr(curve: Point[]): number | null {
  if (curve.length < 2) return null;
  const first = curve[0];
  const last = curve[curve.length - 1];
  if (first.value <= 0) return null;
  const years =
    (new Date(last.date).getTime() - new Date(first.date).getTime()) / (DAY_MS * 365.25);
  if (!Number.isFinite(years) || years <= 0) return null;
  return (Math.pow(last.value / first.value, 1 / years) - 1) * 100;
}

/** Annualised Sharpe from daily curve returns. Risk-free assumed zero —
    stated rather than hidden, because a non-zero rate would need a source. */
export function sharpe(curve: Point[]): number | null {
  if (curve.length < 3) return null;
  const rets: number[] = [];
  for (let i = 1; i < curve.length; i++) {
    const prev = curve[i - 1].value;
    if (prev > 0) rets.push(curve[i].value / prev - 1);
  }
  if (rets.length < 2) return null;
  const mean = rets.reduce((a, b) => a + b, 0) / rets.length;
  const variance = rets.reduce((a, r) => a + (r - mean) ** 2, 0) / (rets.length - 1);
  const sd = Math.sqrt(variance);
  if (!sd) return null;
  return (mean / sd) * Math.sqrt(PERIODS_PER_YEAR);
}

export type MonthCell = { year: number; month: number; pct: number };

/** Month-over-month percentage change, bucketed from the curve's last value
    in each calendar month. */
export function monthlyReturns(curve: Point[]): MonthCell[] {
  if (curve.length < 2) return [];
  const lastOfMonth = new Map<string, Point>();
  for (const p of curve) {
    const d = new Date(p.date);
    if (Number.isNaN(d.getTime())) continue;
    lastOfMonth.set(`${d.getUTCFullYear()}-${d.getUTCMonth()}`, p);
  }
  const keys = [...lastOfMonth.keys()].sort((a, b) => {
    const [ay, am] = a.split("-").map(Number);
    const [by, bm] = b.split("-").map(Number);
    return ay - by || am - bm;
  });

  const out: MonthCell[] = [];
  // Seed with the curve's opening value so the first month is measured from
  // inception rather than being silently dropped.
  let prev = curve[0].value;
  for (const k of keys) {
    const [year, month] = k.split("-").map(Number);
    const end = lastOfMonth.get(k)!.value;
    if (prev > 0) out.push({ year, month, pct: (end / prev - 1) * 100 });
    prev = end;
  }
  return out;
}

/** Heatmap intensity bucket, matching harmony.css's data-v scale. */
export function intensity(pct: number): string {
  const a = Math.abs(pct);
  if (a < 0.25) return "flat";
  const band = a < 1 ? 1 : a < 3 ? 2 : a < 6 ? 3 : 4;
  return `${pct >= 0 ? "g" : "l"}${band}`;
}

export const MONTH_LABELS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];
