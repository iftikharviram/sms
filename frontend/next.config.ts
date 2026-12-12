import type { NextConfig } from "next";

// The page and the API are different origins (3000 -> 8000), so the CSP has
// to name the API explicitly or every fetch and every student photo dies.
// The default MUST match api.ts's own `|| "http://localhost:8000/api/v1"`
// fallback: with no env var set (plain `npm run dev`/`npm run build`) the app
// calls :8000, and naming :8001 here would block every request at runtime -
// a mismatch no build-time check can catch, because the login page fetches
// nothing.
const apiOrigin = (() => {
  try {
    return new URL(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").origin;
  } catch {
    return "http://localhost:8000";
  }
})();

// `ws:`/`wss:` only in dev, where the bundler needs them for HMR.
const dev = process.env.NODE_ENV === "development";
const connectSrc = ["'self'", apiOrigin, ...(dev ? ["ws:", "wss:"] : [])].join(" ");

const contentSecurityPolicy = [
  "default-src 'self'",
  // Next.js ships its hydration payload as inline <script>, which is why
  // script-src cannot drop 'unsafe-inline' without moving to per-request
  // nonces. It still stops the payload an injected tag usually carries: an
  // external <script src=...>, a rewritten <base>, a form posting off-site.
  //
  // 'unsafe-eval' is development-only: React calls eval to reconstruct
  // server-side error stacks in the browser (Next.js CSP guide), and without
  // it every `next dev` page reports "eval() is not supported in this
  // environment". Neither React nor Next.js uses eval in production, so the
  // deployed header stays exactly as strict as before.
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  // Inline styles are how Tailwind's classes reach the page.
  "style-src 'self' 'unsafe-inline'",
  // blob: covers the upload previews and the generated downloads.
  `img-src 'self' data: blob: ${apiOrigin}`,
  "font-src 'self' data:",
  `connect-src ${connectSrc}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  // No legitimate page frames this app; this is the clickjacking half of it.
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=(), payment=()",
  },
];

const nextConfig: NextConfig = {
  // Emit .next/standalone/ so the Docker runtime image can run `node server.js`
  // without shipping the whole node_modules tree.
  output: "standalone",
  images: {
    remotePatterns: [
      {
        protocol: "http",
        hostname: "localhost",
        port: "8000",
        pathname: "/uploads/**",
      },
      {
        // Containerised backend publishes on 8001 (8000 stays the dev server).
        protocol: "http",
        hostname: "localhost",
        port: "8001",
        pathname: "/uploads/**",
      },
    ],
    unoptimized: true,
  },
  headers: async () => [
    {
      source: "/(.*)",
      headers: securityHeaders,
    },
  ],
};

export default nextConfig;
