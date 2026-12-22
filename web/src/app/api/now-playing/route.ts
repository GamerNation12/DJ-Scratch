import { verifyToken } from "@/lib/jwt";
import { NextResponse } from "next/server";
import { sql, withDbTimeout } from "@/lib/db";

const LASTFM_API_KEY = process.env.LASTFM_API_KEY || "eee299142ac5fe73e5eb5dcd1c29bcae";

export const revalidate = 15; // Short cache so polls share responses instead of stampeding DB + Last.fm.
export const maxDuration = 15; // Fail fast instead of hanging to Vercel's 300s kill.

// 15s in-memory cache for the public ?user= path (one per serverless instance).
const PUBLIC_CACHE = new Map<string, { data: unknown; expires: number }>();
const PUBLIC_CACHE_TTL_MS = 15_000;

function emptyNowPlaying(user: string) {
  return {
    user,
    artist: "",
    track: "",
    album: "",
    nowPlaying: false,
    playedAt: null,
    source: "db" as const,
  };
}

interface SessionUser {
  id: string;
}

export async function GET(req: Request) {
  const { searchParams } = new URL(req.url);
  const userParam = searchParams.get("user");

  // Public read-only path: GET /api/now-playing?user=<lastfm-username|discord-id>
  if (userParam !== null) {
    const username = userParam.trim();
    if (!username) {
      return NextResponse.json({ error: "missing user" }, { status: 400 });
    }

    const cacheKey = `np:${username.toLowerCase()}`;
    const now = Date.now();
    const hit = PUBLIC_CACHE.get(cacheKey);
    if (hit && hit.expires > now) {
      return NextResponse.json(hit.data);
    }

    try {
      const profile = await withDbTimeout(sql`
        SELECT us.user_id, us.lastfm_username, us.private_mode
        FROM user_settings us
        WHERE (LOWER(us.lastfm_username) = LOWER(${username}) OR us.user_id = ${username})
        LIMIT 1
      `);

      if (profile.length === 0) {
        return NextResponse.json({ error: "user not found" }, { status: 404 });
      }

      const p = profile[0];
      if (p.private_mode) {
        return NextResponse.json({ error: "profile is private" }, { status: 404 });
      }

      const latest = await withDbTimeout(sql`
        SELECT t.artist_name, t.track_name, t.album_name, l.played_at
        FROM listens l
        JOIN tracks t ON t.id = l.track_id
        WHERE l.user_id = ${p.user_id}
        ORDER BY l.played_at DESC
        LIMIT 1
      `);

      if (latest.length === 0) {
        const shape = emptyNowPlaying(p.lastfm_username || username);
        PUBLIC_CACHE.set(cacheKey, { data: shape, expires: now + PUBLIC_CACHE_TTL_MS });
        return NextResponse.json(shape);
      }

      const l = latest[0];
      const shape = {
        user: p.lastfm_username || username,
        artist: l.artist_name,
        track: l.track_name,
        album: l.album_name,
        nowPlaying: false,
        playedAt: l.played_at instanceof Date ? l.played_at.toISOString() : l.played_at,
        source: "db" as const,
      };
      PUBLIC_CACHE.set(cacheKey, { data: shape, expires: now + PUBLIC_CACHE_TTL_MS });
      return NextResponse.json(shape);
    } catch (error) {
      console.error("Error fetching now playing (public):", error);
      return NextResponse.json({ error: "Internal Server Error" }, { status: 500 });
    }
  }

  const authHeader = req.headers.get("authorization") || req.headers.get("Authorization");
  const token = authHeader?.split(" ")[1];
  const user = token ? await verifyToken(token) : null;
  const session = user ? { user } : null;

  if (!session || !session.user || !(session.user as unknown as SessionUser).id) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const userId = (session.user as unknown as SessionUser).id;

  try {
    const row = await withDbTimeout(sql`
      SELECT lastfm_username FROM user_settings WHERE user_id = ${userId}
    `);

    if (row.length === 0 || !row[0].lastfm_username) {
      return NextResponse.json({ playing: false, error: "not_linked" });
    }

    const lastfmUsername = row[0].lastfm_username;

    const res = await fetch(
      `https://ws.audioscrobbler.com/2.0/?method=user.getrecenttracks&user=${lastfmUsername}&api_key=${LASTFM_API_KEY}&format=json&limit=1`,
      { next: { revalidate: 0 }, signal: AbortSignal.timeout(8000) }
    );
    const data = await res.json().catch(() => null);
    if (!data) {
      return NextResponse.json({ playing: false, error: "upstream_timeout" });
    }

    if (data.error) {
      return NextResponse.json({ playing: false, error: data.message });
    }

    const tracks = data.recenttracks?.track;
    if (!tracks || tracks.length === 0) {
      return NextResponse.json({ playing: false });
    }

    const track = tracks[0];
    const isNowPlaying = track["@attr"]?.nowplaying === "true";

    if (isNowPlaying) {
      return NextResponse.json({
        playing: true,
        track: {
          name: track.name,
          artist: track.artist["#text"],
          album: track.album["#text"],
          image: (track.image && track.image.length > 3) ? (track.image[3]["#text"] || track.image[2]["#text"] || null) : null,
          url: track.url,
        }
      });
    }

    return NextResponse.json({ playing: false });
  } catch (error) {
    console.error("Error fetching now playing:", error);
    return NextResponse.json({ playing: false, error: "Internal Server Error" }, { status: 500 });
  }
}
