import type { NextConfig } from "next";

// The web app forwards /api to the FastAPI server, so the browser sees one address.
// Rewrites are fixed at build time: the package image builds with REM_API_URL=http://api:8000.
// (SPEC.md section 4 names a local proxy; until one is chosen this rewrite is that single address.)
const apiUrl = process.env.REM_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  output: "standalone", // self-contained server for the package image
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
