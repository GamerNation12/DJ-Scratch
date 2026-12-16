import { sql } from "@/lib/db";
import ProfileClient from "./ProfileClient";

const BASE = "https://dj-scratch.is-a-fullstack.dev";

// Pre-render public profile URLs at build time so they're immediately
// crawlable. Falls back to dynamic rendering when the DB is unreachable.
export async function generateStaticParams() {
  let rows: Array<{ username: string }> = [];
  try {
    rows = await sql`
      SELECT COALESCE(NULLIF(display_name, ''), discord_username, lastfm_username) AS username
      FROM user_settings
      WHERE COALESCE(private_mode, FALSE) = FALSE
        AND COALESCE(is_banned, FALSE) = FALSE
        AND COALESCE(NULLIF(display_name, ''), discord_username, lastfm_username) IS NOT NULL
      LIMIT 2000
    `;
  } catch {
    // DB unavailable at build time — profiles render dynamically on request.
  }
  return rows.map((r) => ({ username: String(r.username || "") }));
}

export default async function ProfilePage({ params }: { params: Promise<{ username: string }> }) {
  const { username: rawUsername } = await params;
  const username = decodeURIComponent(rawUsername || "");

  // Lightweight server fetch so the HTML contains indexable profile data.
  let initialProfile: any = null;
  try {
    const rows = await sql`
      SELECT user_id, lastfm_username, display_name, bio, website
      FROM user_settings
      WHERE COALESCE(private_mode, FALSE) = FALSE
        AND COALESCE(is_banned, FALSE) = FALSE
        AND (lastfm_username ILIKE ${username} OR display_name ILIKE ${username})
      LIMIT 1
    `;
    if (rows[0]) {
      const r = rows[0];
      let playcount = 0;
      try {
        const pc = await sql`SELECT COUNT(*)::int AS c FROM listens WHERE user_id = ${r.user_id}`;
        playcount = Number(pc[0]?.c || 0);
      } catch {}
      initialProfile = {
        users: [{ name: r.display_name || "User", avatar: null }],
        lastfm_username: r.lastfm_username || null,
        bio: r.bio || null,
        website: r.website || null,
        stats: { playcount, topArtists: [], recentTracks: [], topTracks: [], topAlbums: [] },
      };
    }
  } catch {
    initialProfile = null;
  }

  return <ProfileClient username={username} initialProfile={initialProfile} />;
}
