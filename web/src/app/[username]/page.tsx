import { sql } from "@/lib/db";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import ProfileClient from "./ProfileClient";

const BASE = "https://dj-scratch.is-a-fullstack.dev";

// Per-profile metadata so Googlebot sees unique titles/descriptions.
export async function generateMetadata({ params }: { params: Promise<{ username: string }> }): Promise<Metadata> {
  const { username } = await params;
  const decoded = decodeURIComponent(username || "");

  // Try to fetch the profile for metadata, fall back to generic if DB is down.
  let displayName = decoded;
  let canonicalSlug = decoded;
  let bio: string | null = null;
  let playcount = 0;

  try {
    const rows = await sql`
      SELECT user_id, display_name, discord_username, lastfm_username, bio
      FROM user_settings
      WHERE COALESCE(private_mode, FALSE) = FALSE
        AND COALESCE(is_banned, FALSE) = FALSE
        AND (user_id = ${decoded} OR LOWER(lastfm_username) = LOWER(${decoded})
          OR LOWER(display_name) = LOWER(${decoded}) OR LOWER(discord_username) = LOWER(${decoded}))
      ORDER BY CASE
        WHEN LOWER(lastfm_username) = LOWER(${decoded}) THEN 0
        WHEN LOWER(display_name) = LOWER(${decoded}) THEN 1
        WHEN LOWER(discord_username) = LOWER(${decoded}) THEN 2
        ELSE 3
      END
      LIMIT 1
    `;
    if (rows[0]) {
      const r = rows[0];
      displayName = r.display_name || r.discord_username || r.lastfm_username || decoded;
      canonicalSlug = String(r.lastfm_username || r.display_name || r.discord_username || r.user_id || decoded).trim();
      bio = r.bio || null;
      try {
        const pc = await sql`SELECT COUNT(*)::int AS c FROM listens WHERE user_id = ${r.user_id}`;
        playcount = Number(pc[0]?.c || 0);
      } catch {}
    }
  } catch {
    // DB unavailable — use the username as-is.
  }

  const title = `${displayName} | DJ Scratch Profile`;
  const description = bio
    ? `${String(bio).replace(/\s+/g, " ").slice(0, 140)} — ${displayName}'s DJ Scratch music profile with ${playcount.toLocaleString()} recorded plays.`
    : `${displayName}'s DJ Scratch music profile: listening history, top artists, tracks, and ${playcount.toLocaleString()} recorded plays.`;
  const canonical = `${BASE}/${encodeURIComponent(canonicalSlug)}`;

  return {
    title,
    description,
    alternates: { canonical },
    openGraph: {
      title,
      description,
      url: canonical,
      type: "profile",
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
    },
  };
}

export default async function ProfilePage({ params }: { params: Promise<{ username: string }> }) {
  const { username: rawUsername } = await params;
  const username = decodeURIComponent(rawUsername || "");

  // Server-side fetch so the HTML contains indexable profile data.
  let initialProfile: any = null;
  let profileFound = false;

  try {
    const rows = await sql`
      SELECT user_id, lastfm_username, discord_username, display_name, bio, website
      FROM user_settings
      WHERE COALESCE(private_mode, FALSE) = FALSE
        AND COALESCE(is_banned, FALSE) = FALSE
        AND (user_id = ${username} OR LOWER(lastfm_username) = LOWER(${username})
          OR LOWER(display_name) = LOWER(${username}) OR LOWER(discord_username) = LOWER(${username}))
      ORDER BY CASE
        WHEN LOWER(lastfm_username) = LOWER(${username}) THEN 0
        WHEN LOWER(display_name) = LOWER(${username}) THEN 1
        WHEN LOWER(discord_username) = LOWER(${username}) THEN 2
        ELSE 3
      END
      LIMIT 1
    `;
    if (rows[0]) {
      const r = rows[0];
      profileFound = true;
      let playcount = 0;
      let topArtists: Array<{ name: string; playcount: number }> = [];
      let recentTracks: Array<{ name: string; artist: string; album: string | null; date: string }> = [];
      try {
        const [pc, artists, recents] = await Promise.all([
          sql`SELECT COUNT(*)::int AS c FROM listens WHERE user_id = ${r.user_id}`,
          sql`SELECT t.artist_name AS name, COUNT(*)::int AS playcount
              FROM listens l JOIN tracks t ON l.track_id = t.id
              WHERE l.user_id = ${r.user_id} AND NULLIF(TRIM(t.artist_name), '') IS NOT NULL
              GROUP BY t.artist_name ORDER BY playcount DESC, t.artist_name ASC LIMIT 5`,
          sql`SELECT t.track_name AS name, t.artist_name AS artist, t.album_name AS album, l.played_at AS date
              FROM listens l JOIN tracks t ON l.track_id = t.id
              WHERE l.user_id = ${r.user_id} AND NULLIF(TRIM(t.track_name), '') IS NOT NULL
              ORDER BY l.played_at DESC LIMIT 5`,
        ]);
        playcount = Number(pc[0]?.c || 0);
        topArtists = artists.map((artist: any) => ({ ...artist, playcount: Number(artist.playcount) }));
        recentTracks = recents.map((track: any) => ({ ...track, date: new Date(track.date).toISOString() }));
      } catch {}
      initialProfile = {
        users: [{ name: r.display_name || r.discord_username || r.lastfm_username || "User", avatar: null }],
        lastfm_username: r.lastfm_username || null,
        bio: r.bio || null,
        website: r.website || null,
        stats: { playcount, topArtists, recentTracks, topTracks: [], topAlbums: [] },
      };
    }
  } catch {
    initialProfile = null;
  }

  if (!profileFound) {
    // Return a 404 for unknown/private/banned usernames.
    return notFound();
  }

  return <ProfileClient username={username} initialProfile={initialProfile} />;
}
