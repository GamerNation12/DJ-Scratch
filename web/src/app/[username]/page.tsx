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
  let bio: string | null = null;
  let playcount = 0;

  try {
    const rows = await sql`
      SELECT user_id, display_name, lastfm_username, bio
      FROM user_settings
      WHERE COALESCE(private_mode, FALSE) = FALSE
        AND COALESCE(is_banned, FALSE) = FALSE
        AND (lastfm_username ILIKE ${decoded} OR display_name ILIKE ${decoded})
      LIMIT 1
    `;
    if (rows[0]) {
      const r = rows[0];
      displayName = r.display_name || decoded;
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
    ? `${bio} — View ${displayName}'s music listening stats on DJ Scratch (${playcount.toLocaleString()} scrobbles).`
    : `View ${displayName}'s music listening stats on DJ Scratch — Last.fm & Spotify scrobbles, top artists, and recaps.`;

  return {
    title,
    description,
    alternates: { canonical: `${BASE}/${encodeURIComponent(decoded)}` },
    openGraph: {
      title,
      description,
      url: `${BASE}/${encodeURIComponent(decoded)}`,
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
      SELECT user_id, lastfm_username, display_name, bio, website
      FROM user_settings
      WHERE COALESCE(private_mode, FALSE) = FALSE
        AND COALESCE(is_banned, FALSE) = FALSE
        AND (lastfm_username ILIKE ${username} OR display_name ILIKE ${username})
      LIMIT 1
    `;
    if (rows[0]) {
      const r = rows[0];
      profileFound = true;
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

  if (!profileFound) {
    // Return a 404 for unknown/private/banned usernames.
    return notFound();
  }

  return <ProfileClient username={username} initialProfile={initialProfile} />;
}
