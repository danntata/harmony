import { AssetClass, CLASS_LABEL } from "../lib/instruments";

const CLASS_COLOR: Record<AssetClass, string> = {
  fx: "var(--steel)",
  metal: "var(--gold)",
  crypto: "var(--gain)",
  equity: "var(--ink-3)",
  index: "var(--ink-3)",
  option: "var(--loss)",
};

export default function AssetBadge({ assetClass }: { assetClass?: AssetClass }) {
  if (!assetClass || assetClass === "equity") return null; // equity is the default, unbadged
  const color = CLASS_COLOR[assetClass];
  return (
    <span
      className="rounded px-1.5 py-0.5 text-[9px] font-bold tracking-widest"
      style={{ color, background: `color-mix(in srgb, ${color} 14%, transparent)` }}
    >
      {CLASS_LABEL[assetClass]}
    </span>
  );
}
