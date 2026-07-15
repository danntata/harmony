// Mirror of packages/core/src/harmony_core/instruments.py (keep in sync).
// The API sends asset_class; these helpers handle rendering precision.

export type AssetClass = "fx" | "metal" | "crypto" | "equity" | "index" | "option";

export function decimalsFor(assetClass: AssetClass, ticker: string): number {
  const s = ticker.toUpperCase().replace(/[-/+]/g, "");
  if (assetClass === "fx") return s.endsWith("JPY") ? 3 : 5;
  if (assetClass === "metal") return 2;
  if (assetClass === "crypto") return s.startsWith("BTC") || s.startsWith("ETH") ? 2 : 4;
  return 2;
}

export function pipSize(assetClass: AssetClass, ticker: string): number {
  const s = ticker.toUpperCase().replace(/[-/+]/g, "");
  if (assetClass === "fx") return s.endsWith("JPY") ? 0.01 : 0.0001;
  if (assetClass === "metal") return 0.01;
  return 0.01;
}

export function formatPrice(
  assetClass: AssetClass | undefined,
  ticker: string,
  value: number | null | undefined,
): string {
  if (value == null) return "—";
  return value.toFixed(decimalsFor(assetClass ?? "equity", ticker));
}

export function pipDistance(
  assetClass: AssetClass,
  ticker: string,
  a: number,
  b: number,
): number {
  return Math.round((Math.abs(a - b) / pipSize(assetClass, ticker)) * 10) / 10;
}

export const CLASS_LABEL: Record<AssetClass, string> = {
  fx: "FX", metal: "METAL", crypto: "CRYPTO",
  equity: "EQUITY", index: "INDEX", option: "OPTION",
};

export function hasPips(assetClass: AssetClass | undefined): boolean {
  return assetClass === "fx" || assetClass === "metal";
}
