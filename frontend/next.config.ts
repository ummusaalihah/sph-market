import type { NextConfig } from "next";
import { resolve } from "node:path";

const apiOrigin = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";
const nextConfig: NextConfig = {
  distDir: process.env.NODE_ENV === "development" ? ".next-dev" : ".next",
  outputFileTracingRoot: resolve(__dirname, ".."),
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};

export default nextConfig;
