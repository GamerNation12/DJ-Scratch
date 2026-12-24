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

  // Only list public profiles with actual listening data. Last.fm usernames
  // are the preferred stable URL; imported-only accounts use their user ID,
  // which the profile route also resolves. Avoid display-name aliases.
  try {
    const rows = await sql`
      SELECT DISTINCT ON (
        LOWER(COALESCE(NULLIF(TRIM(u.lastfm_username), ''), CAST(u.user_id AS TEXT)))
      ) COALESCE(NULLIF(TRIM(u.lastfm_username), ''), CAST(u.user_id AS TEXT)) AS slug
      FROM user_settings u
      JOIN listens l ON l.user_id = u.user_id
      WHERE COALESCE(u.private_mode, FALSE) = FALSE
        AND COALESCE(u.is_banned, FALSE) = FALSE
      ORDER BY LOWER(COALESCE(NULLIF(TRIM(u.lastfm_username), ''), CAST(u.user_id AS TEXT)))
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
