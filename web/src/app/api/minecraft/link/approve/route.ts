import { NextResponse } from "next/server";
import { verifyToken } from "@/lib/jwt";
import { approveLink, cleanCode, musicProfile } from "@/lib/minecraftLink";

export const dynamic = "force-dynamic";
export const maxDuration = 15;

// POST { code }, logged in: this account belongs to the player behind the code.
export async function POST(req: Request) {
  const token = req.headers.get("authorization")?.split(" ")[1];
  const user = token ? await verifyToken(token) : null;
  if (!user?.id) return NextResponse.json({ error: "login" }, { status: 401 });

  const body = await req.json().catch(() => null);
  try {
    const profile = await musicProfile(String(user.id));
    if ("error" in profile) return NextResponse.json(profile, { status: 409 });
    const player = await approveLink(cleanCode(body?.code), String(user.id));
    if (!player) return NextResponse.json({ error: "expired" }, { status: 404 });
    return NextResponse.json({ success: true, player });
  } catch (error) {
    console.error("Minecraft link approval failed:", error);
    return NextResponse.json({ error: "Internal Server Error" }, { status: 500 });
  }
}
