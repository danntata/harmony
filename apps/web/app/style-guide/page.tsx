import type { CSSProperties } from "react";

/* Harmony OS — design foundation.
   Every component below renders with the shipping classes from harmony.css
   plus the material layer. If a component is not on this page, it is not in
   the system. This page is static by design: it shows all states at once
   rather than requiring interaction to reveal them. */

export const metadata = { title: "Design system · Harmony OS" };

const v = (o: Record<string, string | number>) => o as CSSProperties;

function Section({
  id,
  title,
  note,
  children,
}: {
  id: string;
  title: string;
  note?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-6" aria-labelledby={id}>
      <div className="row row--between row--baseline mb-3">
        <h2 className="t-lg w-600" id={id}>
          {title}
        </h2>
        {note ? <p className="t-2xs dim">{note}</p> : null}
      </div>
      {children}
    </section>
  );
}

const SWATCHES: { token: string; role: string; note?: string }[] = [
  { token: "--bg", role: "Page canvas" },
  { token: "--surface", role: "Card default" },
  { token: "--surface-2", role: "Raised / controls" },
  { token: "--surface-3", role: "Active / pressed" },
  { token: "--border", role: "Hairline" },
  { token: "--border-strong", role: "Emphasised edge" },
  { token: "--accent", role: "Accent — fills only", note: "never on type" },
  { token: "--accent-text", role: "Accent — type safe", note: "8.1:1 at the default gold" },
  { token: "--gain", role: "Positive" },
  { token: "--loss", role: "Negative" },
  { token: "--warn", role: "Attention" },
  { token: "--info", role: "Neutral category" },
];

const TYPE_SCALE: { cls: string; label: string; sample: string }[] = [
  { cls: "t-3xl", label: "3xl · 32", sample: "Net liquidation" },
  { cls: "t-2xl", label: "2xl · 24", sample: "Section heading" },
  { cls: "t-xl", label: "xl · 20", sample: "Card title" },
  { cls: "t-lg", label: "lg · 16", sample: "Subheading" },
  { cls: "t-md", label: "md · 14", sample: "Body copy sits here" },
  { cls: "t-sm", label: "sm · 12", sample: "Secondary copy" },
  { cls: "t-xs", label: "xs · 11", sample: "Meta and captions" },
];

export default function StyleGuide() {
  return (
    <>
      <header className="page-head">
        <div>
          <p className="label label--accent">Foundation</p>
          <h1 className="page-head__title mt-1">Harmony OS</h1>
          <p className="page-head__sub">
            Tokens, material and every shipping component. Glossy obsidian
            ground, glass chrome, raised controls — and data left deliberately
            matte, because a figure a principal acts on needs hard edges.
          </p>
        </div>
        <div className="page-head__actions">
          <span className="live">Foundation build</span>
        </div>
      </header>

      {/* ---------------------------------------------------------------- */}
      <Section
        id="sg-material"
        title="The material"
        note="the four treatments, side by side"
      >
        <div className="grid g-auto gap-4">
          <article className="card">
            <p className="label">Raised · card</p>
            <p className="t-sm dim mt-2">
              Catches light along its top edge. A sub-4% sheen — enough to read
              as a material, far too slight to move any text ratio.
            </p>
          </article>

          <article className="card card--inset">
            <p className="label">Recessed · well</p>
            <p className="t-sm dim mt-2">
              Cut into the ground rather than floating on it. Used for inputs
              and for the segmented track.
            </p>
          </article>

          <article className="card card--accent">
            <p className="label label--accent">Accented</p>
            <p className="t-sm dim mt-2">
              Carries the single gold light source. Reserved for the one thing
              on a surface that wants the eye.
            </p>
          </article>

          <article className="card matte">
            <p className="label">Matte · data</p>
            <p className="t-sm dim mt-2">
              No sheen, no glass, no shadow. Every table, chart, heatmap and
              meter lives here on purpose.
            </p>
          </article>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}
      <Section id="sg-colour" title="Colour" note="semantic, never literal">
        <div className="card card--flush">
          <div className="grid g-auto-sm gap-3">
            {SWATCHES.map((s) => (
              <div key={s.token} className="row gap-3">
                <span
                  aria-hidden="true"
                  style={v({
                    width: "2.25rem",
                    height: "2.25rem",
                    borderRadius: "var(--r-md)",
                    background: `var(${s.token})`,
                    border: "1px solid var(--border-strong)",
                    flex: "0 0 auto",
                  })}
                />
                <span className="col" style={v({ minWidth: 0 })}>
                  <span className="t-sm w-600 truncate">{s.role}</span>
                  <span className="t-2xs dim mono truncate">{s.token}</span>
                  {s.note ? (
                    <span className="t-2xs" style={v({ color: "var(--accent-text)" })}>
                      {s.note}
                    </span>
                  ) : null}
                </span>
              </div>
            ))}
          </div>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}
      <Section id="sg-type" title="Typography" note="three faces, one job each">
        <div className="grid g-2 gap-4">
          <div className="card">
            {TYPE_SCALE.map((t) => (
              <div key={t.cls} className="row row--between row--baseline mt-2">
                <span className={t.cls}>{t.sample}</span>
                <span className="t-2xs dim mono nowrap">{t.label}</span>
              </div>
            ))}
          </div>

          <div className="card">
            <p className="label">The ceremonial figure</p>
            {/* .figure sets the serif face only — it carries no size. Pair it
                with a scale class, or use .stat__value--hero which sizes to
                its card via cqi. */}
            <p className="figure t-3xl mt-2">$42,837,219</p>
            <p className="t-sm dim mt-2">
              Cormorant Garamond, kept scarce — one figure per surface — so it
              still carries weight when it appears.
            </p>
            <div className="divider" />
            <p className="label">Tabular figures</p>
            <p className="mono t-md mt-2">
              1,204.55 · 0.8231 · −6.40% · 09:31:07
            </p>
            <p className="t-sm dim mt-2">
              JetBrains Mono, tabular by default, so digits never reflow as
              prices tick.
            </p>
          </div>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}
      <Section id="sg-buttons" title="Buttons" note="32px default target">
        <div className="card">
          <div className="row row--wrap gap-2">
            <button type="button" className="btn btn--primary">Stage order</button>
            <button type="button" className="btn btn--secondary">Review</button>
            <button type="button" className="btn">Default</button>
            <button type="button" className="btn btn--ghost">Ghost</button>
            <button type="button" className="btn btn--success">Approve</button>
            <button type="button" className="btn btn--danger">Reject</button>
            <button type="button" className="btn" disabled>Disabled</button>
          </div>
          <div className="divider" />
          <div className="row row--wrap gap-2">
            <button type="button" className="btn btn--sm">Small</button>
            <button type="button" className="btn">Default</button>
            <button type="button" className="btn btn--lg">Large</button>
            <span className="kbd">⌘K</span>
          </div>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}
      <Section id="sg-controls" title="Controls" note="raised to touch, recessed to type into">
        <div className="grid g-2 gap-4">
          <div className="card">
            <p className="label mb-2">Segmented</p>
            <div className="segmented" role="group" aria-label="Range">
              <button type="button" className="segmented__btn" aria-pressed="false">1D</button>
              <button type="button" className="segmented__btn" aria-pressed="true">1M</button>
              <button type="button" className="segmented__btn" aria-pressed="false">1Y</button>
            </div>

            <p className="label mb-2 mt-5">Chips</p>
            <div className="row row--wrap gap-2">
              <button type="button" className="chip" aria-pressed="true">Earnings</button>
              <button type="button" className="chip" aria-pressed="false">Macro</button>
              <button type="button" className="chip" aria-pressed="false">Dividends</button>
            </div>
          </div>

          <div className="card">
            <p className="label mb-2">Field</p>
            <div className="field">
              <input
                className="field__input"
                placeholder="Search symbols…"
                aria-label="Search symbols"
              />
            </div>

            <p className="label mb-2 mt-5">Composer</p>
            <div className="composer">
              <textarea
                className="composer__input"
                rows={2}
                placeholder="Describe a strategy in plain English…"
                aria-label="Describe a strategy"
              />
              <div className="composer__foot">
                <span className="t-2xs dim">Five agents interpret and backtest it.</span>
                <button type="button" className="btn btn--primary btn--sm">Run</button>
              </div>
            </div>
          </div>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}
      <Section id="sg-data" title="Data display" note="matte — no gloss, no glass">
        <div className="grid g-2 gap-4">
          <div className="card">
            <div className="stat">
              <p className="label">Net liquidation value</p>
              <p className="stat__value stat__value--hero">
                $42,837,219<span className="stat__sup">.04</span>
              </p>
              <div className="stat__delta mt-2">
                <span className="pill pill--gain">▲ +$384,219.12</span>
                <span className="t-2xs dim mono">today</span>
              </div>
            </div>

            <div className="divider" />

            <div className="meter-row">
              <div className="meter-row__head">
                <span className="label">Risk utilisation</span>
                <span className="mono t-sm">62%</span>
              </div>
              <div
                className="meter"
                role="meter"
                aria-valuenow={62}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label="Risk utilisation against value-at-risk limit"
              >
                <div className="meter__fill" style={v({ "--fill": 0.62 })} />
              </div>
            </div>

            <div className="meter-row mt-4">
              <div className="meter-row__head">
                <span className="label">Momentum · MTD</span>
                <span className="mono t-sm gain">+12.4%</span>
              </div>
              <div
                className="meter"
                role="meter"
                aria-valuenow={12.4}
                aria-valuemin={0}
                aria-valuemax={16.7}
                aria-label="Momentum month-to-date return"
              >
                <div className="meter__fill meter__fill--gain" style={v({ "--fill": 0.74 })} />
              </div>
            </div>
          </div>

          <div className="card card--flush">
            <div className="card__head">
              <h3 className="card__title">Positions</h3>
              <span className="live">Live</span>
            </div>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Symbol</th>
                    <th scope="col" className="tr">Last</th>
                    <th scope="col" className="tr">Day</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    ["XAUUSD", "2,401.88", "+0.84%", true],
                    ["EURUSD", "1.0932", "−0.21%", false],
                    ["NVDA", "248.05", "+2.16%", true],
                  ].map(([sym, last, day, up]) => (
                    <tr key={sym as string}>
                      <td>
                        <span className="table__sym">{sym}</span>
                      </td>
                      <td className="num tr">{last}</td>
                      <td className={`num tr ${up ? "gain" : "loss"}`}>{day}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div className="card mt-4">
          <p className="label mb-3">Pills — always carry a text label, never hue alone</p>
          <div className="row row--wrap gap-2">
            <span className="pill pill--gain">▲ Gain</span>
            <span className="pill pill--loss">▼ Loss</span>
            <span className="pill pill--accent">Staged</span>
            <span className="pill pill--warn">Contested</span>
            <span className="pill pill--info">Scheduled</span>
            <span className="pill pill--neutral">Archived</span>
            <span className="pill pill--outline">Draft</span>
          </div>
          <div className="divider" />
          <div className="row row--wrap gap-4">
            <span className="live">Streaming</span>
            <span className="live live--stale">Delayed 15m</span>
            <span className="live live--off">Disconnected</span>
          </div>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}
      <Section id="sg-agents" title="Agents & conversation">
        <div className="grid g-2 gap-4">
          <div className="grid g-auto-sm gap-3">
            {[
              ["agent--momentum", "Momentum", "price-action · 60d", "8.2", 0.82],
              ["agent--risk", "Risk", "drawdown · exposure", "5.4", 0.54],
              ["agent--macro", "Macro", "rates · liquidity", "6.9", 0.69],
            ].map(([mod, name, role, score, fill]) => (
              <article key={name as string} className={`agent ${mod}`}>
                <div className="agent__head">
                  <span className="agent__avatar" aria-hidden="true">
                    {(name as string)[0]}
                  </span>
                  <div>
                    <h3 className="agent__name">{name}</h3>
                    <p className="agent__role">{role}</p>
                  </div>
                  <p className="agent__score nowrap">
                    <b>{score}</b> <span>/ 10</span>
                  </p>
                </div>
                <div
                  className="meter"
                  role="meter"
                  aria-valuenow={Number(score)}
                  aria-valuemin={0}
                  aria-valuemax={10}
                  aria-label={`${name} agent score`}
                >
                  <div className="meter__fill" style={v({ "--fill": fill as number })} />
                </div>
              </article>
            ))}
          </div>

          <div className="card">
            <div className="card__head">
              <h3 className="card__title">Conversation</h3>
            </div>
            <div className="thread">
              <div className="msg msg--user">
                <span className="msg__avatar" aria-hidden="true">D</span>
                <div className="msg__bubble">
                  <p className="msg__meta">You · 09:31</p>
                  <p className="msg__text">
                    Momentum on gold, four-hour, six percent stop.
                  </p>
                </div>
              </div>
              <div className="msg msg--agent">
                <span className="msg__avatar" aria-hidden="true">H</span>
                <div className="msg__bubble">
                  <p className="msg__meta">Harmony · 09:31</p>
                  <p className="msg__text">
                    Read as a 20-period breakout on XAUUSD H4. Backtesting the
                    exact setup now.
                  </p>
                  <span className="thinking" aria-label="Thinking">
                    <span />
                    <span />
                    <span />
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}
      <Section id="sg-states" title="States" note="empty and degraded are design work">
        <div className="grid g-2 gap-4">
          <div className="card">
            <div className="empty">
              <p className="empty__title">No contested signals</p>
              <p className="empty__body">
                When the quant desk disagrees with the agents beyond the
                threshold, the signal is held here for your decision.
              </p>
            </div>
          </div>
          <div className="card">
            <p className="label mb-3">Toast</p>
            <div className="toast toast--gain">
              <span>Order staged · XAUUSD</span>
              <button type="button" className="toast__undo">Undo</button>
            </div>
            <div className="toast toast--loss mt-3">
              <span>Validation unavailable — retrying</span>
            </div>
          </div>
        </div>
      </Section>
    </>
  );
}
