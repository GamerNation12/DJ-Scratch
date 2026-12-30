import { NextResponse } from "next/server";
import { cleanCode, createLink, LINK_MINUTES, waitingPlayer } from "@/lib/minecraftLink";
import { upstreamJson } from "@/lib/upstream";

export const dynamic = "force-dynamic";
export const maxDuration = 15;

// POST { player }: the game's server starts a login.
export async function POST(req: Request) {
  const body = await req.json().catch(() => null);
  const player = String(body?.player ?? "");
  if (!/^\w{1,16}$/.test(player)) {
    return NextResponse.json({ error: "Invalid player name." }, { status: 400 });
  }
  const address =
    req.headers.get("x-real-ip") || req.headers.get("x-forwarded-for")?.split(",")[0].trim() || "unknown";
  try {
    const link = await createLink(player, address);
    if (!link) return NextResponse.json({ error: "Too many logins. Try again in a few minutes." }, { status: 429 });
    return NextResponse.json({ ...link, minutes: LINK_MINUTES });
  } catch (error) {
    console.error("Minecraft link start failed:", error);
    return NextResponse.json({ error: "Internal Server Error" }, { status: 500 });
  }
}

/** The player's skin from Mojang, so the page can show their head. */
async function skinOf(player: string): Promise<string | null> {
  try {
    const profile = await upstreamJson(`https://api.mojang.com/users/profiles/minecraft/${player}`, 3600, 2500);
    if (!profile?.id) return null;
    const full = await upstreamJson(
      `https://sessionserver.mojang.com/session/minecraft/profile/${profile.id}`, 3600, 2500);
    const textures = full?.properties?.find((p: { name: string }) => p.name === "textures")?.value;
    const url: unknown = JSON.parse(Buffer.from(textures, "base64").toString()).textures?.SKIN?.url;
    const match = /^https?:\/\/(textures\.minecraft\.net\/texture\/[0-9a-f]+)$/.exec(String(url));
    return match ? `https://${match[1]}` : null;
  } catch {
    return null;
  }
}

// GET ?code=: who the page is about to link.
export async function GET(req: Request) {
  const code = cleanCode(new URL(req.url).searchParams.get("code"));
  if (code.length !== 8) return NextResponse.json({ error: "expired" }, { status: 404 });
  try {
    const player = await waitingPlayer(code);
    if (!player) return NextResponse.json({ error: "expired" }, { status: 404 });
    return NextResponse.json({ player, skin: await skinOf(player) });
  } catch (error) {
    console.error("Minecraft link lookup failed:", error);
    return NextResponse.json({ error: "Internal Server Error" }, { status: 500 });
  }
}
