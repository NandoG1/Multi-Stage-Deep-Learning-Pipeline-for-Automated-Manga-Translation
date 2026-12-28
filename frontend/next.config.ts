import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async rewrites() {
    const apiOrigin = (
      process.env.API_SERVER_URL ??
      process.env.NEXT_PUBLIC_API_URL ??
      "http://localhost:5000"
    ).replace(/\/+$/, "");

    return [
      {
        source: "/backend/:path*",
        destination: `${apiOrigin}/:path*`,
      },
    ];
  },
  experimental: {
    agentUpgrade: "security",
    // /backend/kai/manga/translate runs the whole ML pipeline, which takes
    // minutes per chapter; the rewrite proxy otherwise aborts after 30 s.
    proxyTimeout: 30 * 60 * 1000,
    // Request bodies above this are silently truncated by the proxy; match the
    // backend's 100 MB upload limit.
    proxyClientMaxBodySize: "100mb",
  },
  cacheComponents: true,
  partialPrefetching: true,
  reactCompiler: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
