/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  typedRoutes: true,
  webpack: (config) => {
    config.resolve = config.resolve || {};
    config.resolve.alias = {
      ...(config.resolve.alias || {}),
      canvas: false,
    };
    return config;
  },
  async headers() {
    const authFrameHeaders = [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
      { key: "X-Robots-Tag", value: "noindex, nofollow, noarchive" },
      { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
    ];
    return [
      { source: "/", headers: authFrameHeaders },
      { source: "/login", headers: authFrameHeaders },
      { source: "/login/:path*", headers: authFrameHeaders },
    ];
  },
  async redirects() {
    return [
      {
        source: "/builder",
        destination: "/builder/templates/quotation-templates",
        permanent: false,
      },
      {
        source: "/builder/templates",
        destination: "/builder/templates/quotation-templates",
        permanent: false,
      },
      {
        source: "/builder/templates/benefit-templates",
        destination: "/builder/templates/quotation-templates",
        permanent: false,
      },
      {
        source: "/builder/templates/:id/builder",
        destination: "/builder/templates/quotation-templates",
        permanent: false,
      },
    ];
  },
};

export default nextConfig;
