import { NextResponse } from "next/server";
import { approvedBy, musicProfile } from "@/lib/minecraftLink";

export const dynamic = "force-dynamic";
export const maxDuration = 15;

// POST { secret }: the game's server asks whether its player is done.
export async function POST(req: Request) {
  const body = await req.json().catch(() => null);
  const secret = String(body?.secret ?? "");
  if (!/^[\w-]{43}$/.test(secret)) return NextResponse.json({ status: "expired" });
  try {
    const userId = await approvedBy(secret);
    if (userId === undefined) return NextResponse.json({ status: "expired" });
    if (userId === null) return NextResponse.json({ status: "waiting" });
    const profile = await musicProfile(userId);
    if ("error" in profile) return NextResponse.json({ status: "expired" });
    return NextResponse.json({ status: "linked", name: profile.name, discordId: userId });
  } catch (error) {
    console.error("Minecraft link check failed:", error);
    return NextResponse.json({ error: "Internal Server Error" }, { status: 500 });
  }
}
