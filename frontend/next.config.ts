import type { NextConfig } from "next";
import { resolve } from "node:path";

const apiOrigin = process.env.API_ORIGIN ?? "http://127.0.0.1:8000";
const nextConfig: NextConfig = {
  htmlLimitedBots: /.*/,
  distDir: process.env.NODE_ENV === "development" ? ".next-dev" : ".next",
  outputFileTracingRoot: resolve(__dirname, ".."),
  async redirects() {
    return [
      {
        source: "/refunds",
        has: [{ type: "query", key: "order_id" }],
        destination: "/admin/refunds",
        permanent: false,
      },
    ];
  },
  async rewrites() {
    return [
      {
        source:
          "/admin/:section(dashboard|products|procurement|pricing|payments|orders|customers|inventory|reports|notifications|staff|settings|audit-logs|account)/:path*",
        destination: "/:section/:path*",
      },
      { source: "/api/:path*", destination: `${apiOrigin}/api/:path*` },
    ];
  },
};

export default nextConfig;
