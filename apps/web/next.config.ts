import type { NextConfig } from "next";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// Next.js hydration requires inline scripts; Tailwind/Framer inject inline
// styles. Everything else is locked to self + the API origin.
//
// 'unsafe-eval' is added in DEVELOPMENT ONLY. The Next dev bundler evaluates
// its HMR runtime with eval(); without this the dev bundle silently fails to
// execute and the app renders server HTML that never hydrates — no console
// error, just a dead page. Production builds contain no eval, so the shipped
// policy stays strict. Never let this reach a production header.
const DEV = process.env.NODE_ENV !== "production";

const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${DEV ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  `connect-src 'self' ${API}`,
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  // same-origin only: the Signal Journey board (PS-E) embeds our own surfaces
  // in a drawer; cross-origin framing (clickjacking) stays blocked.
  "frame-ancestors 'self'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");

const nextConfig: NextConfig = {
  // The floating "N" badge Next.js paints bottom-left in development sits
  // directly over the rail's user footer. It is a dev-only overlay and never
  // ships, but it obscures a real control while working, so it is off.
  devIndicators: false,

  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=(), payment=()",
          },
        ],
      },
    ];
  },
};

export default nextConfig;
