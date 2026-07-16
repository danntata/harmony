"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Disclaimer from "../../components/Disclaimer";
import DemoPortfolio from "../../components/DemoPortfolio";
import { authFetch, getToken } from "../../lib/auth";

type Position = {
  id: string;
  ticker: string;
  quantity: number;
  sector: string;
  cost_basis: number | null;
  price: number | null;
  value: number;
  weight_pct: number;
  day_change_pct: number | null;
  pnl: number | null;
  pnl_pct: number | null;
};

type PortfolioData = {
  valuation: { total_value: number; day_pnl: number; positions: Position[] };
  risk: {
    diversification_score: number | null;
    sector_exposure: { sector: string; weight_pct: number }[];
    top_position: { ticker: string; weight_pct: number } | null;
    concentration_warning: boolean;
    sharpe: number | null;
    sharpe_status: string;
  };
};

type CsvRow = { ticker: string; quantity: number; cost_basis?: number; sector?: string };

/** Minimal CSV parser: comma-separated, double-quote escaping. */
function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') inQuotes = false;
      else cell += ch;
    } else if (ch === '"') inQuotes = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); cell = "";
      if (row.some((c) => c.trim() !== "")) rows.push(row);
      row = [];
    } else cell += ch;
  }
  row.push(cell);
  if (row.some((c) => c.trim() !== "")) rows.push(row);
  return rows;
}

const FIELDS = ["ticker", "quantity", "cost_basis", "sector", "ignore"] as const;

export default function PortfolioPage() {
  const router = useRouter();
  const [data, setData] = useState<PortfolioData | null>(null);
  const [form, setForm] = useState({ ticker: "", quantity: "", cost_basis: "", sector: "" });
  const [formError, setFormError] = useState<string | null>(null);

  // CSV wizard state
  const [csv, setCsv] = useState<string[][] | null>(null);
  const [mapping, setMapping] = useState<string[]>([]);
  const [preview, setPreview] = useState<{ valid: number; invalid: number; rows: { row: number; ticker: string; problems: string[] }[] } | null>(null);
  const [importing, setImporting] = useState(false);

  const load = useCallback(() => {
    authFetch("/v1/portfolios").then((r) => r.json()).then(setData).catch(() => {});
  }, []);

  useEffect(() => {
    if (!getToken()) { router.push("/login"); return; }
    load();
  }, [load, router]);

  async function addHolding(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    const res = await authFetch("/v1/portfolios/holdings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ticker: form.ticker,
        quantity: Number(form.quantity),
        cost_basis: form.cost_basis ? Number(form.cost_basis) : null,
        sector: form.sector || "Unassigned",
      }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setFormError(typeof body.detail === "string" ? body.detail : "Could not add holding");
      return;
    }
    setForm({ ticker: "", quantity: "", cost_basis: "", sector: "" });
    load();
  }

  async function remove(id: string) {
    await authFetch(`/v1/portfolios/holdings/${id}`, { method: "DELETE" });
    load();
  }

  function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    file.text().then((text) => {
      const rows = parseCsv(text);
      if (rows.length < 2) return;
      setCsv(rows);
      // naive auto-mapping from the header row
      setMapping(
        rows[0].map((h) => {
          const key = h.toLowerCase().trim();
          if (["ticker", "symbol"].includes(key)) return "ticker";
          if (["quantity", "qty", "shares", "units"].includes(key)) return "quantity";
          if (key.includes("cost") || key.includes("price")) return "cost_basis";
          if (key.includes("sector")) return "sector";
          return "ignore";
        }),
      );
      setPreview(null);
    });
  }

  function mappedRows(): CsvRow[] {
    if (!csv) return [];
    return csv.slice(1).map((cells) => {
      const row: Record<string, string> = {};
      mapping.forEach((field, i) => {
        if (field !== "ignore" && cells[i] !== undefined) row[field] = cells[i].trim();
      });
      return {
        ticker: row.ticker ?? "",
        quantity: Number(row.quantity ?? 0),
        cost_basis: row.cost_basis ? Number(row.cost_basis) : undefined,
        sector: row.sector || undefined,
      };
    }).filter((r) => r.ticker && r.quantity > 0);
  }

  async function runPreview() {
    const res = await authFetch("/v1/portfolios/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rows: mappedRows(), dry_run: true }),
    });
    setPreview(await res.json());
  }

  async function commitImport() {
    setImporting(true);
    const res = await authFetch("/v1/portfolios/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rows: mappedRows(), dry_run: false }),
    });
    setImporting(false);
    if (res.ok) {
      setCsv(null); setPreview(null);
      load();
    }
  }

  const positions = data?.valuation.positions ?? [];

  return (
    <div className="flex flex-col gap-5">
      <div className="glass flex flex-wrap items-center gap-4 px-5 py-3">
        <h1 className="font-display text-2xl">Portfolio</h1>
        {data && (
          <span className="font-mono text-sm" style={{ color: "var(--ink-2)" }}>
            ${data.valuation.total_value.toLocaleString()} ·{" "}
            <span style={{ color: data.valuation.day_pnl >= 0 ? "var(--gain)" : "var(--loss)" }}>
              {data.valuation.day_pnl >= 0 ? "+" : ""}{data.valuation.day_pnl.toLocaleString()} today
            </span>
          </span>
        )}
        <label className="ml-auto cursor-pointer text-sm underline" style={{ color: "var(--steel)" }}>
          Import CSV
          <input type="file" accept=".csv,text/csv" className="hidden" onChange={onFile} />
        </label>
      </div>

      {/* CSV wizard */}
      {csv && (
        <section className="glass p-5">
          <h2 className="font-display text-lg font-semibold mb-2">CSV import — map columns</h2>
          <div className="overflow-x-auto">
            <table className="text-xs">
              <thead>
                <tr>
                  {csv[0].map((h, i) => (
                    <th key={`${h}-${i}`} className="px-2 pb-2 text-left">
                      <div style={{ color: "var(--ink-3)" }}>{h}</div>
                      <select
                        value={mapping[i]}
                        onChange={(e) => setMapping(mapping.map((m, j) => (j === i ? e.target.value : m)))}
                        className="glass mt-1 px-1 py-0.5"
                      >
                        {FIELDS.map((f) => <option key={f} value={f}>{f}</option>)}
                      </select>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {csv.slice(1, 4).map((r, i) => (
                  <tr key={i} style={{ color: "var(--ink-2)" }}>
                    {r.map((c, j) => <td key={j} className="px-2 py-0.5">{c}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center gap-3">
            <button type="button" onClick={runPreview} className="rounded-xl px-4 py-1.5 text-sm font-semibold" style={{ background: "var(--steel)", color: "var(--ground)" }}>
              Validate
            </button>
            {preview && (
              <>
                <span className="text-sm" style={{ color: "var(--ink-2)" }}>
                  {preview.valid} valid · {preview.invalid} invalid
                </span>
                {preview.invalid === 0 && preview.valid > 0 && (
                  <button type="button" disabled={importing} onClick={commitImport} className="rounded-xl px-4 py-1.5 text-sm font-semibold disabled:opacity-50" style={{ background: "var(--gain)", color: "var(--ground)" }}>
                    {importing ? "Importing…" : `Import ${preview.valid} holdings`}
                  </button>
                )}
              </>
            )}
            <button type="button" onClick={() => { setCsv(null); setPreview(null); }} className="text-sm underline" style={{ color: "var(--ink-3)" }}>
              cancel
            </button>
          </div>
          {preview?.rows.filter((r) => r.problems.length > 0).slice(0, 5).map((r) => (
            <p key={r.row} className="mt-1 text-xs" style={{ color: "var(--loss)" }}>
              Row {r.row + 1} ({r.ticker}): {r.problems.join(", ")}
            </p>
          ))}
        </section>
      )}

      {/* holdings table */}
      <section className="glass overflow-x-auto p-5">
        <table className="w-full text-sm" style={{ minWidth: "40rem" }}>
          <thead>
            <tr className="text-left text-[10px] uppercase tracking-widest" style={{ color: "var(--ink-3)" }}>
              <th className="pb-2">Ticker</th><th>Qty</th><th>Price</th><th>Value</th>
              <th>Weight</th><th>Day</th><th>P&L</th><th>Sector</th><th></th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {positions.map((pos) => (
              <tr key={pos.id} className="border-t" style={{ borderColor: "var(--border)" }}>
                <td className="py-2 font-bold">
                  <a href={`/research/${pos.ticker}`} className="hover:underline">{pos.ticker}</a>
                </td>
                <td>{pos.quantity}</td>
                <td>{pos.price ?? "—"}</td>
                <td>${pos.value.toLocaleString()}</td>
                <td>{pos.weight_pct}%</td>
                <td style={{ color: (pos.day_change_pct ?? 0) >= 0 ? "var(--gain)" : "var(--loss)" }}>
                  {pos.day_change_pct != null ? `${pos.day_change_pct}%` : "—"}
                </td>
                <td style={{ color: (pos.pnl ?? 0) >= 0 ? "var(--gain)" : "var(--loss)" }}>
                  {pos.pnl != null ? `${pos.pnl >= 0 ? "+" : ""}${pos.pnl.toLocaleString()}` : "—"}
                </td>
                <td className="font-sans text-xs" style={{ color: "var(--ink-2)" }}>{pos.sector}</td>
                <td>
                  <button type="button" onClick={() => remove(pos.id)} aria-label={`Remove ${pos.ticker}`} className="text-xs underline" style={{ color: "var(--ink-3)" }}>
                    remove
                  </button>
                </td>
              </tr>
            ))}
            {positions.length === 0 && (
              <tr><td colSpan={9} className="py-6 text-center font-sans" style={{ color: "var(--ink-3)" }}>
                No holdings yet — add one below or import a CSV.
              </td></tr>
            )}
          </tbody>
        </table>
      </section>

      {/* add holding */}
      <section className="glass p-5">
        <h2 className="mb-3 font-display text-lg font-semibold">Add holding</h2>
        <form onSubmit={addHolding} className="flex flex-wrap gap-2">
          <input required value={form.ticker} onChange={(e) => setForm({ ...form, ticker: e.target.value })} placeholder="Ticker" className="glass w-28 px-3 py-1.5 font-mono text-sm outline-none" aria-label="Ticker" />
          <input required type="number" step="any" min="0.000001" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} placeholder="Quantity" className="glass w-28 px-3 py-1.5 font-mono text-sm outline-none" aria-label="Quantity" />
          <input type="number" step="any" min="0" value={form.cost_basis} onChange={(e) => setForm({ ...form, cost_basis: e.target.value })} placeholder="Cost/share" className="glass w-28 px-3 py-1.5 font-mono text-sm outline-none" aria-label="Cost basis" />
          <input value={form.sector} onChange={(e) => setForm({ ...form, sector: e.target.value })} placeholder="Sector (optional)" className="glass w-36 px-3 py-1.5 text-sm outline-none" aria-label="Sector" />
          <button type="submit" className="rounded-xl px-4 py-1.5 text-sm font-semibold" style={{ background: "var(--steel)", color: "var(--ground)" }}>
            Add
          </button>
        </form>
        {formError && <p className="mt-2 text-sm" style={{ color: "var(--loss)" }}>{formError}</p>}
      </section>

      {/* risk */}
      {data && positions.length > 0 && (
        <section className="glass p-5">
          <h2 className="mb-3 font-display text-lg font-semibold">Risk</h2>
          <div className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
            <span>Diversification score: <b className="font-mono">{data.risk.diversification_score ?? "—"}</b>/100</span>
            {data.risk.top_position && (
              <span>Top position: <b className="font-mono">{data.risk.top_position.ticker} {data.risk.top_position.weight_pct}%</b>
                {data.risk.concentration_warning && <b style={{ color: "var(--loss)" }}> ⚠ concentrated</b>}
              </span>
            )}
            <span>Sharpe: <b className="font-mono">{data.risk.sharpe ?? data.risk.sharpe_status}</b></span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {data.risk.sector_exposure.map((s) => (
              <span key={s.sector} className="glass px-2.5 py-1 text-xs">
                {s.sector} <b className="font-mono">{s.weight_pct}%</b>
              </span>
            ))}
          </div>
        </section>
      )}
      <DemoPortfolio />
      <Disclaimer />
    </div>
  );
}
