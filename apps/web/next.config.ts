import type { NextConfig } from "next";

// The browser only ever talks to this Next.js app. Requests to /api/* are proxied to the
// FastAPI backend, so the session cookie is first-party, httpOnly and SameSite=Lax, and
// the backend is never exposed to the browser directly (no CORS needed).
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  // Invitation and password-reset links carry tokens in the URL: never leak them via Referer.
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  // ADR-008: Cache Components is off. This app shows per-user, per-organisation data;
  // keeping previous routes mounted (React Activity) could keep one user's data in the DOM
  // after logout. Revisit when server-rendered, cacheable pages are added.
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
