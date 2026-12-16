import type { NextConfig } from "next";

// The backend's address as the browser reaches it (see src/lib/api.ts). In
// production nginx serves both under one origin, so 'self' already covers it.
const apiBase = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";
const isDev = process.env.NODE_ENV !== "production";

// One policy for every page. The theme script in layout.tsx and Next's own
// hydration scripts are inline, so script-src needs 'unsafe-inline' unless the
// app moves to per-request nonces; everything else is locked to this origin.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self' ${apiBase}${isDev ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  // A second dev server (the e2e run) needs its own build folder, or Next refuses to start beside the first.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  poweredByHeader: false,
  // The app has no <Image> use; turning the optimiser off removes the
  // /_next/image endpoint and the image-library advisories that go with it.
  images: { unoptimized: true },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
          },
        ],
      },
    ];
  },
};

export default nextConfig;
