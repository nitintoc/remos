import type { NextConfig } from "next";

// The web app forwards /api to the FastAPI server, so the browser sees one address.
// Rewrites are fixed at build time: the package image builds with REM_API_URL=http://api:8000.
// (SPEC.md section 4 names a local proxy; until one is chosen this rewrite is that single address.)
const apiUrl = process.env.REM_API_URL ?? "http://127.0.0.1:8000";

// Files up to 100 MB (REM_FILE_MAX_BYTES in the API). Next buffers request bodies that pass the
// rewrite and cuts them at this size (default 10 MB). One byte more than the API allows, so a
// larger file still arrives too large and is refused, never silently shortened to a valid size.
const MAX_FILE_BYTES = 100 * 1024 * 1024;

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  output: "standalone", // self-contained server for the package image
  experimental: { proxyClientMaxBodySize: MAX_FILE_BYTES + 1 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
