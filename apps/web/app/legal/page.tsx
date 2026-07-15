import { headers } from "next/headers";

const API_INTERNAL = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

async function brandName(): Promise<string> {
  try {
    const host = (await headers()).get("host") ?? "";
    const res = await fetch(
      `${API_INTERNAL}/v1/public/theme?host=${encodeURIComponent(host)}`,
      { cache: "no-store" },
    );
    if (res.ok) return (await res.json()).brand_name ?? "Harmony Capital";
  } catch {
    /* fall through */
  }
  return "Harmony Capital";
}

export default async function LegalPage() {
  const brand = await brandName();
  return (
    <article className="glass mx-auto flex max-w-2xl flex-col gap-5 p-8 text-sm leading-relaxed">
      <h1 className="font-display text-2xl">Legal & disclosures</h1>

      <section>
        <h2 className="font-display text-lg font-semibold mb-1">
          Research, not investment advice
        </h2>
        <p style={{ color: "var(--ink-2)" }}>
          {brand} is a research and analysis tool. All output — analyses,
          ratings, trade ideas, signals, backtests, and briefs — is produced by
          an AI system for informational purposes only. Nothing on this
          platform constitutes investment advice, a recommendation, an offer,
          or a solicitation to buy or sell any security or digital asset.
          {brand} is not a registered investment adviser or broker-dealer.
        </p>
      </section>

      <section>
        <h2 className="font-display text-lg font-semibold mb-1">
          No order execution
        </h2>
        <p style={{ color: "var(--ink-2)" }}>
          The platform does not connect to brokerages for order placement and
          cannot execute trades. Any trading decisions you make based on this
          research are yours alone.
        </p>
      </section>

      <section>
        <h2 className="font-display text-lg font-semibold mb-1">Risk disclosure</h2>
        <p style={{ color: "var(--ink-2)" }}>
          Investing involves substantial risk, including possible loss of
          principal. AI-generated research can be wrong, incomplete, or
          outdated. Backtest and simulation results are hypothetical, do not
          reflect real trading costs or slippage, and do not predict future
          returns. Past performance — real or simulated — does not guarantee
          future results.
        </p>
      </section>

      <section>
        <h2 className="font-display text-lg font-semibold mb-1">Your data</h2>
        <p style={{ color: "var(--ink-2)" }}>
          You can export all data linked to your account or delete your
          account at any time from Settings → Security. Deleting your account
          removes your personal data; analyses you triggered are retained by
          your workspace with the personal link removed. Workspace
          administrators may additionally configure automatic data-retention
          windows.
        </p>
      </section>
    </article>
  );
}
