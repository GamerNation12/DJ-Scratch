import type { MetadataRoute } from "next";
import { sql } from "@/lib/db";

const BASE = "https://dj-scratch.is-a-fullstack.dev";

// Regenerate hourly so eligible public profiles appear without a redeploy.
export const revalidate = 3600;

// Public content pages. App-gated pages (admin, dashboard, import,
// logging-in, login-callback, music, friends) stay out of the index.
const STATIC_PATHS = [
  "/",
  "/commands",
  "/leaderboard",
  "/download",
  "/support",
  "/guidelines",
  "/terms",
  "/privacy",
  "/community",
  "/tools",
  "/tools/pace",
  "/tools/taste",
  "/tools/whoknows",
];

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const urls: MetadataRoute.Sitemap = STATIC_PATHS.map((p) => ({
    url: `${BASE}${p}`,
    changeFrequency: p === "/" ? "daily" : "weekly",
    priority: p === "/" ? 1 : 0.7,
  }));

  // Only list profiles that the route can resolve and that have actual
  // listening data. Use the Last.fm username because it is the stable key
  // rendered by the profile route; display names and Discord aliases can
  // otherwise create duplicate URLs for the same profile.
  try {
    const rows = await sql`
      SELECT DISTINCT ON (LOWER(TRIM(u.lastfm_username))) TRIM(u.lastfm_username) AS slug
      FROM user_settings u
      JOIN listens l ON l.user_id = u.user_id
      WHERE COALESCE(u.private_mode, FALSE) = FALSE
        AND COALESCE(u.is_banned, FALSE) = FALSE
        AND NULLIF(TRIM(u.lastfm_username), '') IS NOT NULL
      ORDER BY LOWER(TRIM(u.lastfm_username))
    `;
    for (const r of rows as any[]) {
      if (!r.slug) continue;
      urls.push({
        url: `${BASE}/${encodeURIComponent(r.slug)}`,
        priority: 0.6,
      });
    }
  } catch {
    // DB unreachable at build time — static pages still index.
  }
  return urls;
}
