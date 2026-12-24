import type { MetadataRoute } from "next";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        allow: "/",
        // Let crawlers read page-level noindex directives on private and
        // short-link routes. API endpoints do not contain indexable pages.
        disallow: ["/api/"],
      },
    ],
    sitemap: "https://dj-scratch.is-a-fullstack.dev/sitemap.xml",
    host: "https://dj-scratch.is-a-fullstack.dev",
  };
}
