import type { Metadata } from "next";
import "./globals.css";

const brand = process.env.NEXT_PUBLIC_BRAND_NAME ?? "Harmony Capital";

export const metadata: Metadata = {
  title: brand,
  description: "AI research desk — institutional depth, retail simplicity.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased flex flex-col">
        <header
          className="px-6 py-3 border-b"
          style={{ borderColor: "var(--border)" }}
        >
          <a href="/" className="font-display text-lg tracking-wide">
            {brand}
          </a>
        </header>
        <main className="mx-auto w-full max-w-4xl flex-1 px-6 py-8">{children}</main>
        <footer
          className="px-6 py-4 text-center text-xs"
          style={{ color: "var(--ink-3)" }}
        >
          {brand} produces research and analysis. It does not provide investment
          advice.
        </footer>
      </body>
    </html>
  );
}
