import type { NextConfig } from "next";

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
};

export default nextConfig;
