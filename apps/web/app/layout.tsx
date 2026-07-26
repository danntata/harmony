import type { Metadata } from "next";
import { headers } from "next/headers";
import { Inter, Cormorant_Garamond, JetBrains_Mono } from "next/font/google";

// Load order matters: design system → material treatment → app bridge.
import "./harmony.css";
import "./harmony-material.css";
import "./globals.css";

/* Fonts are downloaded and self-hosted at build time by next/font. This is not
   a preference: our CSP is `default-src 'self'` with `font-src 'self' data:`,
   so the mockup's <link> to fonts.googleapis.com would be blocked outright. */
const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-inter",
  display: "swap",
});

const cormorant = Cormorant_Garamond({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-cormorant",
  display: "swap",
});

const jetbrains = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-jetbrains",
  display: "swap",
});

const API_INTERNAL = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

type Theme = {
  brand_name: string;
  theme_tokens: Record<string, string>;
  logo_light_url: string | null;
  logo_dark_url: string | null;
};

const FALLBACK: Theme = {
  brand_name: "Harmony Capital",
  theme_tokens: {},
  logo_light_url: null,
  logo_dark_url: null,
};

async function fetchTheme(): Promise<Theme> {
  try {
    const host = (await headers()).get("host") ?? "";
    const res = await fetch(
      `${API_INTERNAL}/v1/public/theme?host=${encodeURIComponent(host)}`,
      { cache: "no-store" }, // runtime theming: no rebuilds, no caching
    );
    if (!res.ok) return FALLBACK;
    return (await res.json()) as Theme;
  } catch {
    return FALLBACK;
  }
}

export async function generateMetadata(): Promise<Metadata> {
  const theme = await fetchTheme();
  return {
    title: theme.brand_name,
    description: "AI research desk — institutional depth, retail simplicity.",
    manifest: "/manifest.json",
  };
}

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const theme = await fetchTheme();
  const cssVars = Object.entries(theme.theme_tokens)
    .filter(([k]) => k.startsWith("--"))
    .map(([k, v]) => `${k}:${v}`)
    .join(";");

  const fontVars = `${inter.variable} ${cormorant.variable} ${jetbrains.variable}`;

  return (
    /* Dark-only identity (confirmed 2026-07-26). The light "vellum" token block
       survives in harmony.css and is re-activated by flipping this one
       attribute — nothing else in the system needs to move. */
    <html lang="en" data-theme="dark" className={fontVars}>
      <head>
        {/* NEVER render a falsy expression here: `{"" && ...}` puts an empty
            text node in <head>, browsers strip head text nodes at parse time,
            and the hydration mismatch crashes React and drops every
            stylesheet (removeChild-of-null — debugged 2026-07-16). */}
        {cssVars ? <style>{`:root{${cssVars}}`}</style> : null}
      </head>
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>

        {/* TRANSITIONAL — the Harmony rail + topbar shell lands in the next
            step. Until then this renders content directly so the design
            foundation can be reviewed without half-built chrome around it. */}
        <main id="main" className="page">
          {children}
        </main>

        <footer className="foot">
          {theme.brand_name} produces research and analysis. It does not provide
          investment advice.{" "}
          <a href="/legal">Legal &amp; disclosures</a>
        </footer>
      </body>
    </html>
  );
}
