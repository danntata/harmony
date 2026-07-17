import type { Metadata } from "next";
import { headers } from "next/headers";
import "./globals.css";
import NotificationBell from "../components/NotificationBell";
import AuthNav from "./nav";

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

  return (
    <html lang="en">
      <head>
        {/* NEVER render a falsy expression here: `{"" && ...}` puts an empty
            text node in <head>, browsers strip head text nodes at parse time,
            and the hydration mismatch crashes React and drops every
            stylesheet (removeChild-of-null — debugged 2026-07-16). */}
        {cssVars ? <style>{`:root{${cssVars}}`}</style> : null}
      </head>
      <body className="min-h-screen antialiased flex flex-col">
        <header
          className="flex items-center px-6 py-3 border-b"
          style={{ borderColor: "var(--border)" }}
        >
          <a href="/" className="font-display text-lg tracking-wide">
            {theme.brand_name}
          </a>
          <AuthNav />
          <span className="ml-4">
            <NotificationBell />
          </span>
        </header>
        <main className="mx-auto w-full max-w-4xl flex-1 px-6 py-8">{children}</main>
        <footer
          className="px-6 py-4 text-center text-xs"
          style={{ color: "var(--ink-3)" }}
        >
          {theme.brand_name} produces research and analysis. It does not provide
          investment advice.{" "}
          <a href="/legal" className="underline">
            Legal & disclosures
          </a>
        </footer>
      </body>
    </html>
  );
}
