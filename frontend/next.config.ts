import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The dev server is opened as both localhost and 127.0.0.1. Without this,
  // the second origin never receives the client script and the page stays inert.
  allowedDevOrigins: ["127.0.0.1"],
  experimental: {
    proxyClientMaxBodySize: "40mb",
  },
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
