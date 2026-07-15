export default function Disclaimer({ leverage = false }: { leverage?: boolean }) {
  return (
    <p
      className="text-xs text-center py-2"
      style={{ color: "var(--ink-3)" }}
      role="note"
    >
      Research and analysis produced by an AI system — not investment advice,
      an offer, or a recommendation to buy or sell any security.
      {leverage &&
        " FX, metals, and other leveraged products carry substantial risk of rapid loss and are not suitable for all investors."}
    </p>
  );
}
