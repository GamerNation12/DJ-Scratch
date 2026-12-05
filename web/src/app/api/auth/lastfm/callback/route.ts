import { NextResponse } from "next/server";
import { sql } from "@/lib/db";
import crypto from "crypto";
import { signToken } from '@/lib/jwt';
import { refreshLoginMessage } from '@/lib/loginRefresh';

const ENC_KEY = "dj-scratch-lastfm-v1";
function dec(hex: string): string {
  const buf = Buffer.from(hex, "hex");
  const result = Buffer.alloc(buf.length);
  for (let i = 0; i < buf.length; i++) {
    result[i] = buf[i] ^ ENC_KEY.charCodeAt(i % ENC_KEY.length);
  }
  return result.toString();
}

export async function GET(req: Request) {
  const { searchParams } = new URL(req.url);
  const token = searchParams.get("token");
  const discordId = searchParams.get("discord_id"); // Optional for web login
  const state = searchParams.get("state");

  if (!token) {
    // NOTE: no per-route CORS headers — middleware.ts echoes the caller
    // origin. A second Allow-Origin value would fail the browser check.
    return NextResponse.json(
      { success: false, error: "Missing token parameter." },
      { status: 400 }
    );
  }

  const apiKey = process.env.LASTFM_API_KEY || dec("55584810531004445b581e5b534212515c151055525b1e41534b58475a511d54");
  const sharedSecret = process.env.LASTFM_SHARED_SECRET || process.env.LASTFM_SECRET_KEY || process.env.LASTFM_API_SECRET || dec("51591c435a13564c5b0a4f0a53474d540f18120554081f175a4a5011505a1e08");
  console.error("DEBUG Last.fm api_key:", apiKey ? apiKey.slice(0, 8) + "..." : "undefined", "env var:", !!process.env.LASTFM_API_KEY);

  // Account-linking callbacks must carry the HMAC the bot put in the login
  // URL. Without this, anyone could pair their own Last.fm token with any
  // Discord ID by calling the callback directly. When no shared secret is
  // configured (e.g. a host without LASTFM_SHARED_SECRET/LASTFM_API_SECRET),
  // the bot degrades to an unsigned state — accept it so /login keeps working.
  if (discordId && sharedSecret) {
    if (!/^\d{5,25}$/.test(discordId)) {
      return NextResponse.json({ success: false, error: "Invalid Discord ID." }, { status: 400 });
    }
    const [issuedAt, providedSignature] = (state || "").split(".");
    const issuedSeconds = Number(issuedAt);
    const nowSeconds = Math.floor(Date.now() / 1000);
    if (
      !providedSignature ||
      !Number.isInteger(issuedSeconds) ||
      Math.abs(nowSeconds - issuedSeconds) > 30 * 60
    ) {
      return NextResponse.json(
        { success: false, error: "Invalid or expired login state. Please run /login again." },
        { status: 403 }
      );
    }
    const expectedSignature = crypto
      .createHmac("sha256", sharedSecret)
      .update(`lastfm-link:${discordId}:${issuedAt}`)
      .digest("hex");
    const providedBuffer = Buffer.from(providedSignature, "hex");
    const expectedBuffer = Buffer.from(expectedSignature, "hex");
    if (
      providedBuffer.length !== expectedBuffer.length ||
      !crypto.timingSafeEqual(providedBuffer, expectedBuffer)
    ) {
      return NextResponse.json(
        { success: false, error: "Invalid or expired login state. Please run /login again." },
        { status: 403 }
      );
    }
  }

  try {
    // Generate api_sig
    // Last.fm requires alphabetical sorting of parameters
    // Params: api_key, method, token
    const sigString = `api_key${apiKey}formatjsonmethodauth.getSessiontoken${token}${sharedSecret}`;
    const apiSig = crypto.createHash("md5").update(sigString, "utf8").digest("hex");
    console.error("DEBUG Last.fm api_sig call:", { apiKey: apiKey?.slice(0, 8), sharedSecret: !!sharedSecret, apiSig });

    const params = new URLSearchParams({
      method: "auth.getSession",
      api_key: apiKey,
      token,
      api_sig: apiSig,
      format: "json",
    });
    const url = `https://ws.audioscrobbler.com/2.0/?${params.toString()}`;
    
    const res = await fetch(url);
    const data = await res.json();
    console.error("DEBUG Last.fm response:", { status: res.status, data });

    if (data.error || !data.session?.name) {
      console.error("Last.fm Auth Error:", data);
      return NextResponse.json(
        { success: false, error: `Last.fm Authentication Failed: ${data.message || "Unknown error"}` },
        { status: 400 }
      );
    }

    const lastfmUsername = data.session.name;

    // Web Login Flow
    if (!discordId) {
      const rows = await sql`SELECT user_id, discord_username FROM user_settings WHERE lastfm_username ILIKE ${lastfmUsername}`;

      if (rows.length === 0) {
        return NextResponse.redirect(new URL('/?error=NoAccountLinked', req.url));
      }

      const userId = rows[0].user_id;
      let username = rows[0].discord_username || lastfmUsername;
      let avatarUrl = "";

      // Try to fetch discord info using bot token
      if (process.env.DISCORD_TOKEN) {
        try {
          const dRes = await fetch(`https://discord.com/api/v10/users/${userId}`, {
            headers: { Authorization: `Bot ${process.env.DISCORD_TOKEN}` }
          });
          if (dRes.ok) {
            const dData = await dRes.json();
            username = dData.global_name || dData.username;
            if (dData.avatar) {
              avatarUrl = `https://cdn.discordapp.com/avatars/${userId}/${dData.avatar}.png`;
            }
          }
        } catch (e) {
          console.error("Failed to fetch discord user during last.fm login:", e);
        }
      }

      const jwt = await signToken({
        id: userId,
        name: username,
        image: avatarUrl,
      });

      await sql`CREATE TABLE IF NOT EXISTS website_logs (id SERIAL PRIMARY KEY, user_id TEXT, username TEXT, action TEXT, details TEXT, timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`;
      await sql`
        INSERT INTO website_logs (user_id, username, action, details) VALUES (${userId}, ${username}, 'Website Login', 'User logged in via Last.fm')
      `;

      return NextResponse.redirect(new URL(`/logging-in#token=${jwt}`, req.url));
    }

    // Account Linking Flow
    await sql`
      INSERT INTO user_settings (user_id, lastfm_username)
      VALUES (${discordId}, ${lastfmUsername})
      ON CONFLICT (user_id) DO UPDATE SET lastfm_username = EXCLUDED.lastfm_username
    `;

    // Log the action
    try {
      await sql`CREATE TABLE IF NOT EXISTS website_logs (id SERIAL PRIMARY KEY, user_id TEXT, username TEXT, action TEXT, details TEXT, timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`;
      await sql`
        INSERT INTO website_logs (user_id, username, action, details) VALUES (${discordId}, ${discordId}, 'Account Linked', ${`Linked Last.fm account: ${lastfmUsername}`})
      `;
      await sql`
        DELETE FROM website_logs WHERE id NOT IN (SELECT id FROM website_logs ORDER BY timestamp DESC LIMIT 200)
      `;
    } catch (e) {
      console.error("Failed to log website action:", e);
    }

    // Prefix flow: refresh the original `,login` message (slash flow is
    // handled via the interaction webhook below).
    if (!searchParams.get("interaction_token") && discordId) {
      try {
        const origin = new URL(req.url).origin;
        await refreshLoginMessage({
          channelId: searchParams.get("channel_id"),
          messageId: searchParams.get("message_id"),
          userId: discordId,
          siteOrigin: origin,
          linkedLastfmUsername: lastfmUsername,
        });
      } catch (e) {
        console.error("Failed to refresh login message:", e);
      }
    }

    const interactionToken = searchParams.get("interaction_token");
    const appId = process.env.DISCORD_APPLICATION_ID || searchParams.get("app_id");

    if (interactionToken && appId) {
      try {
        await fetch(`https://discord.com/api/v10/webhooks/${appId}/${interactionToken}/messages/@original`, {
          method: 'PATCH',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({
            embeds: [{
              title: "✅ Account Linked!",
              description: `Successfully linked your Discord to Last.fm account: **${lastfmUsername}**`,
              color: 0x4caf50
            }],
            components: []
          })
        });
      } catch (e) {
        console.error("Failed to update discord message:", e);
      }
    }

    // Return JSON response (CORS comes from middleware.ts)
    return NextResponse.json(
      { success: true, username: lastfmUsername },
      { status: 200 }
    );
  } catch (error) {
    console.error("Callback Error:", error);
    return NextResponse.json(
      { success: false, error: "Internal Server Error while linking account." },
      { status: 500 }
    );
  }
}

export async function OPTIONS(req: Request) {
  return new NextResponse(null, {
    status: 204,
    headers: {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
    },
  });
}
