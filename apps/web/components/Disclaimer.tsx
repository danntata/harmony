export default function Disclaimer({
  leverage = false,
  backtest = false,
}: {
  leverage?: boolean;
  backtest?: boolean;
}) {
  return (
    <p
      className="t-2xs dim"
      style={{ textAlign: "center" }}
      role="note"
    >
      Research and analysis produced by an AI system — not investment advice,
      an offer, or a recommendation to buy or sell any security.
      {backtest &&
        " Backtested and simulated results are hypothetical, do not reflect actual trading, and are not indicative of future performance."}
      {leverage &&
        " FX, metals, and other leveraged products carry substantial risk of rapid loss and are not suitable for all investors."}
    </p>
  );
}
