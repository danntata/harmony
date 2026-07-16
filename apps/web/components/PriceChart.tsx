"use client";

import { CandlestickSeries, ColorType, createChart } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { authFetch } from "../lib/auth";
import { AssetClass, decimalsFor, pipSize } from "../lib/instruments";

type Candle = { time: string; open: number; high: number; low: number; close: number };

function cssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  return (
    getComputedStyle(document.documentElement).getPropertyValue(name).trim() ||
    fallback
  );
}

export default function PriceChart({ ticker, assetClass, interval = "1d" }: { ticker: string; assetClass?: AssetClass; interval?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [source, setSource] = useState<string | null>(null);

  useEffect(() => {
    if (!ref.current) return;
    let disposed = false;
    const chart = createChart(ref.current, {
      height: 260,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: cssVar("--ink-3", "#8494a6"),
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: "rgba(128,128,128,0.08)" },
        horzLines: { color: "rgba(128,128,128,0.08)" },
      },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
    });
    const cls = assetClass ?? "equity";
    const series = chart.addSeries(CandlestickSeries, {
      priceFormat: {
        type: "price",
        precision: decimalsFor(cls, ticker),
        minMove: pipSize(cls, ticker) / 10,
      },
      upColor: cssVar("--gain", "#2e7d5b"),
      downColor: cssVar("--loss", "#a63d40"),
      wickUpColor: cssVar("--gain", "#2e7d5b"),
      wickDownColor: cssVar("--loss", "#a63d40"),
      borderVisible: false,
    });

    authFetch(`/v1/tickers/${ticker}/candles?interval=${interval}`)
      .then((r) => r.json())
      .then((d: { source: string; candles: Candle[] }) => {
        if (disposed) return;
        series.setData(d.candles);
        chart.timeScale().fitContent();
        setSource(d.source);
      })
      .catch(() => {});

    const onResize = () => {
      if (ref.current) chart.applyOptions({ width: ref.current.clientWidth });
    };
    window.addEventListener("resize", onResize);
    onResize();

    return () => {
      disposed = true;
      window.removeEventListener("resize", onResize);
      chart.remove();
    };
  }, [ticker, assetClass, interval]);

  return (
    <div>
      <div ref={ref} className="w-full" />
      {source && (
        <p className="text-[10px] text-right" style={{ color: "var(--ink-3)" }}>
          {interval} candles · {source === "stub" ? "simulated data (dev)" : source}
        </p>
      )}
    </div>
  );
}
