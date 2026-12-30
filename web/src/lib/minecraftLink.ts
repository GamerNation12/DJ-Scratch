import crypto from "crypto";
import { sql, withDbTimeout } from "@/lib/db";

// Links a Minecraft player to a DJ Scratch account for the QuietRestart mod's
// /fm login. The game's server gets a public code (goes in the link the player
// opens) and a secret (only the server has it) to ask whether it was approved.

export const LINK_MINUTES = 10;
const MAX_PER_ADDRESS = 30; // a whole server shares one address
const LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"; // none that look alike

const hash = (value: string) => crypto.createHash("sha256").update(value).digest("hex");

let ready: Promise<unknown> | null = null;
function ensureTable() {
  ready ??= sql`
    CREATE TABLE IF NOT EXISTS minecraft_links (
      code TEXT PRIMARY KEY,
      secret_hash TEXT NOT NULL UNIQUE,
      player TEXT NOT NULL,
      address_hash TEXT NOT NULL,
      user_id TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
  `.catch((error) => {
    ready = null; // try again on the next request
    throw error;
  });
  return withDbTimeout(ready);
}

export function cleanCode(typed: unknown): string {
  return String(typed ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
}

/** Null when this address asked for too many. */
export async function createLink(player: string, address: string) {
  await ensureTable();
  await withDbTimeout(sql`
    DELETE FROM minecraft_links WHERE created_at < NOW() - make_interval(mins => ${LINK_MINUTES})
  `);
  const addressHash = hash(address);
  const [{ count }] = await withDbTimeout(sql`
    SELECT COUNT(*)::int AS count FROM minecraft_links WHERE address_hash = ${addressHash}
  `);
  if (count >= MAX_PER_ADDRESS) return null;

  const code = Array.from({ length: 8 }, () => LETTERS[crypto.randomInt(LETTERS.length)]).join("");
  const secret = crypto.randomBytes(32).toString("base64url");
  await withDbTimeout(sql`
    INSERT INTO minecraft_links (code, secret_hash, player, address_hash)
    VALUES (${code}, ${hash(secret)}, ${player}, ${addressHash})
  `);
  return { code, secret };
}

/** The player waiting behind a code, or null when it was used or ran out. */
export async function waitingPlayer(code: string): Promise<string | null> {
  await ensureTable();
  const rows = await withDbTimeout(sql`
    SELECT player FROM minecraft_links
    WHERE code = ${code} AND user_id IS NULL
      AND created_at > NOW() - make_interval(mins => ${LINK_MINUTES})
  `);
  return rows.length > 0 ? rows[0].player : null;
}

/** Each code can be approved once. Returns the player, or null. */
export async function approveLink(code: string, userId: string): Promise<string | null> {
  await ensureTable();
  const rows = await withDbTimeout(sql`
    UPDATE minecraft_links SET user_id = ${userId}
    WHERE code = ${code} AND user_id IS NULL
      AND created_at > NOW() - make_interval(mins => ${LINK_MINUTES})
    RETURNING player
  `);
  return rows.length > 0 ? rows[0].player : null;
}

/** Undefined when there is no such login (any more), null while nobody approved it yet. */
export async function approvedBy(secret: string): Promise<string | null | undefined> {
  await ensureTable();
  const rows = await withDbTimeout(sql`
    SELECT user_id FROM minecraft_links
    WHERE secret_hash = ${hash(secret)}
      AND created_at > NOW() - make_interval(mins => ${LINK_MINUTES + 1})
  `);
  return rows.length > 0 ? rows[0].user_id : undefined;
}

/** What the game needs to show someone's songs, or why it can't. */
export async function musicProfile(userId: string) {
  const rows = await withDbTimeout(sql`
    SELECT lastfm_username, private_mode, is_banned FROM user_settings WHERE user_id = ${userId}
  `);
  const row = rows[0];
  if (row?.is_banned) return { error: "banned" as const };
  if (!row?.lastfm_username) return { error: "no_lastfm" as const };
  if (row.private_mode) return { error: "private" as const };
  return { name: String(row.lastfm_username) };
}
