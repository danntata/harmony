/* White-label bridge.
 *
 * A tenant stores a palette in `tenant_settings.theme_tokens` and the shell
 * injects it as a `:root` block. Two problems this solves:
 *
 * 1. Stored palettes use the pre-Harmony token names (`--gold`, `--steel`,
 *    `--ground`, `--ink`). Those names no longer exist, so every stored
 *    palette was inert.
 *
 * 2. The injection wrote through ANY `--*` name. A tenant could set
 *    `--font-sans`, `--rail-w` or `--r-full` and restructure the product.
 *    Branding is a palette, not a licence to redesign.
 *
 * The contract is now explicit: a tenant may set the accent and the two
 * P&L colours. Everything else is dropped.
 */

/** Tokens a tenant may set directly, after legacy names are mapped. */
const BRANDABLE = new Set(["--accent", "--gain", "--loss"]);

/** Pre-Harmony names → their Harmony equivalent. */
const LEGACY: Record<string, string> = {
  "--gold": "--accent", // the mockup's gold was the accent
  "--steel": "--info", // the secondary action colour
};

/* `--ground` and `--ink` are deliberately NOT mapped. They were the page
 * ground and body text. The app is dark-only (`data-theme="dark"` in
 * layout.tsx), and honouring a stored light ground would put near-white text
 * on a near-white page — every contrast ratio in the system is computed
 * against `--bg`. Leaving them inert is the safe reading of an old palette.
 * If per-mode tenant tokens land (docs/04 §4.4), revisit. */
const IGNORED = new Set(["--ground", "--ink"]);

/** #rgb / #rrggbb / rgb() / hsl() / a bare colour keyword. No url(), no var(),
 *  no expressions — this string goes straight into a <style> tag. */
const SAFE_COLOR = /^(#[0-9a-f]{3,8}|rgba?\([\d\s.,%/]+\)|hsla?\([\d\s.,%/]+\)|[a-z]{3,20})$/i;

/**
 * Derive the six accent tokens from one brand colour.
 *
 * A tenant setting `--accent` alone would otherwise leave hover, pressed and
 * subtle states gold — the control would change colour and its own hover
 * state would not, which reads as a bug rather than a brand.
 *
 * `color-mix` does the work in the browser, so this stays a string transform
 * with no colour library and no build step.
 */
function accentFamily(color: string): Record<string, string> {
  return {
    "--accent": color,
    "--accent-hover": `color-mix(in srgb, ${color} 82%, white)`,
    "--accent-press": `color-mix(in srgb, ${color} 88%, black)`,
    // Lightened for legibility: accent-as-text sits on --bg, where the design
    // system's own value carries 8.1:1.
    "--accent-text": `color-mix(in srgb, ${color} 86%, white)`,
    "--accent-subtle": `color-mix(in srgb, ${color} 13%, transparent)`,
    "--accent-line": `color-mix(in srgb, ${color} 28%, transparent)`,
  };
}

/**
 * Turn a stored palette into a `:root` declaration body, or "" if the tenant
 * has nothing brandable. The caller must not render a `<style>` tag for an
 * empty string — a falsy expression in `<head>` breaks hydration (see the
 * comment in layout.tsx).
 */
export function brandCss(tokens: Record<string, string> | null | undefined): string {
  if (!tokens) return "";

  const out: Record<string, string> = {};

  for (const [rawKey, rawValue] of Object.entries(tokens)) {
    const key = LEGACY[rawKey] ?? rawKey;
    if (IGNORED.has(rawKey)) continue;

    const value = String(rawValue).trim();
    if (!SAFE_COLOR.test(value)) continue;

    if (key === "--accent") {
      Object.assign(out, accentFamily(value));
    } else if (key === "--info") {
      out["--info"] = value;
      out["--info-subtle"] = `color-mix(in srgb, ${value} 13%, transparent)`;
    } else if (BRANDABLE.has(key)) {
      out[key] = value;
      // gain/loss each carry a text and a subtle variant used by pills.
      out[`${key}-text`] = `color-mix(in srgb, ${value} 88%, white)`;
      out[`${key}-subtle`] = `color-mix(in srgb, ${value} 13%, transparent)`;
    }
  }

  return Object.entries(out)
    .map(([k, v]) => `${k}:${v}`)
    .join(";");
}
