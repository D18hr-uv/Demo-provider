import type { NextConfig } from "next";

// The browser talks only to this origin; API calls are proxied so the session cookie stays
// first-party (ADR-0001 / P1 plan).
const API_INTERNAL_URL = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${API_INTERNAL_URL}/api/v1/:path*` },
      { source: "/health", destination: `${API_INTERNAL_URL}/health` },
      { source: "/ready", destination: `${API_INTERNAL_URL}/ready` },
    ];
  },
};

export default nextConfig;
