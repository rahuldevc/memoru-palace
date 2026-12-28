import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  experimental: {
    // The /api rewrite otherwise drops a request after 30 silent seconds, and the
    // backend sends nothing until generation finishes.
    proxyTimeout: 600_000,
    // It also truncates bodies over 10 MB. Cover the largest MAX_UPLOAD_BYTES the
    // settings allow (1 GB) plus multipart overhead; the backend enforces the real cap.
    proxyClientMaxBodySize: "1100mb",
  },
  images: {
    remotePatterns: [{ protocol: "https", hostname: "image.pollinations.ai" }],
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${backend}/:path*` },
      { source: "/generated/:path*", destination: `${backend}/static/:path*` },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [{ key: "X-Content-Type-Options", value: "nosniff" }],
      },
    ];
  },
};

export default nextConfig;
