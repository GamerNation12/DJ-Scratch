"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Check, Link2, Loader2, ShieldCheck } from "lucide-react";
import { useSession } from "@/app/providers";
import { loginWithDiscord, loginWithLastfm } from "@/lib/activityAuth";
import { fetchApi } from "@/lib/fetchApi";

type Step = "loading" | "code" | "confirm" | "linking" | "done";

const PROBLEMS: Record<string, string> = {
  expired: "This link was already used or ran out. Type /fm login in Minecraft to get a new one.",
  no_lastfm: "Your DJ Scratch account has no Last.fm yet. Use /login with the bot on Discord, then come back and try again.",
  private: "Your DJ Scratch profile is private, so Minecraft can't show your songs. Turn off private mode in your settings, then try again.",
  banned: "This DJ Scratch account can't be linked.",
  login: "Your login ran out. Log in again to continue.",
};
const FAILED = "Something went wrong. Try again in a moment.";

type Lookup = { player: string; skin: string | null } | { problem: string };

async function lookUp(code: string): Promise<Lookup> {
  try {
    const res = await fetch(`/api/minecraft/link?code=${encodeURIComponent(code)}`);
    const data = await res.json();
    return res.ok ? data : { problem: PROBLEMS[data.error] || FAILED };
  } catch {
    return { problem: FAILED };
  }
}

const TILE = "w-20 h-20 rounded-2xl border border-white/15 shadow-xl shadow-black/40";

/** The front of the head and the hat layer, cut out of the skin. */
function Head({ player, skin }: { player: string; skin: string | null }) {
  if (!skin) {
    return (
      <div className={`${TILE} bg-emerald-500/20 text-emerald-300 flex items-center justify-center text-3xl font-display font-extrabold`}>
        {player[0]?.toUpperCase()}
      </div>
    );
  }
  const layer = (x: number) => ({
    backgroundImage: `url(${skin})`,
    backgroundSize: "800% auto",
    backgroundPosition: `${(x / 56) * 100}% 0`,
    imageRendering: "pixelated" as const,
  });
  // The face starts 8 pixels down in the skin, so each layer is one head taller and moved up.
  return (
    <div role="img" aria-label={`${player}'s Minecraft head`} className={`${TILE} overflow-hidden relative`}>
      {[8, 40].map((x) => (
        <div key={x} className="absolute inset-x-0 -top-full h-[200%]" style={layer(x)} />
      ))}
    </div>
  );
}

function LinkMinecraft() {
  const given = useSearchParams().get("code");
  const { data: session, status } = useSession();
  const [step, setStep] = useState<Step>(given ? "loading" : "code");
  const [code, setCode] = useState("");
  const [player, setPlayer] = useState("");
  const [skin, setSkin] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [loggedOut, setLoggedOut] = useState(false);

  const show = useCallback((typed: string, found: Lookup) => {
    if ("player" in found) {
      setCode(typed);
      setPlayer(found.player);
      setSkin(found.skin);
      setStep("confirm");
    } else {
      setProblem(found.problem);
      setStep("code");
    }
  }, []);

  useEffect(() => {
    if (given) void lookUp(given).then((found) => show(given, found));
  }, [given, show]);

  const logIn = (how: () => Promise<unknown>) => {
    localStorage.setItem("postLoginRedirect", `/link/minecraft?code=${encodeURIComponent(code)}`);
    void how();
  };

  const link = async () => {
    setStep("linking");
    setProblem("");
    try {
      const res = await fetchApi("/api/minecraft/link/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code }),
      });
      const data = await res.json();
      if (res.ok) {
        setStep("done");
        return;
      }
      setProblem(PROBLEMS[data.error] || FAILED);
      if (data.error === "login") setLoggedOut(true);
      setStep(data.error === "expired" ? "code" : "confirm");
    } catch {
      setProblem(FAILED);
      setStep("confirm");
    }
  };

  const loggedIn = status === "authenticated" && !loggedOut;
  const busy = step === "loading" || (step === "confirm" && status === "loading");
  const known = step === "confirm" || step === "linking" || step === "done";

  return (
    <main className="min-h-[calc(100vh-4rem)] bg-plum-950 text-white flex items-center justify-center px-4 py-16 relative overflow-hidden">
      <div className="absolute top-[-10%] left-[-10%] w-96 h-96 bg-emerald-500/15 rounded-full blur-[128px] animate-blob pointer-events-none" />
      <div className="absolute bottom-[-10%] right-[-10%] w-96 h-96 bg-candy/15 rounded-full blur-[128px] animate-blob pointer-events-none" />

      <section
        aria-live="polite"
        className="relative w-full max-w-md bg-plum-900/70 backdrop-blur-xl border border-white/10 rounded-3xl p-7 sm:p-9 shadow-2xl text-center animate-fade-in-up"
      >
        {busy ? (
          <div className="py-16 flex justify-center" role="status" aria-label="Loading">
            <Loader2 className="w-9 h-9 animate-spin text-volt" />
          </div>
        ) : (
          <>
            {known && (
              <div className="flex items-center justify-center gap-4 mb-7">
                <Head player={player} skin={skin} />
                <div
                  className={`w-10 h-10 rounded-full flex items-center justify-center transition-colors duration-500 ${
                    step === "done" ? "bg-volt text-plum-950" : "bg-white/10 text-zinc-300"
                  }`}
                >
                  {step === "done" ? <Check className="w-5 h-5" strokeWidth={3} /> : <Link2 className="w-5 h-5" />}
                </div>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={(loggedIn && session?.user.image) || "/logo.png"} alt="" className={`${TILE} object-cover`} />
              </div>
            )}

            {step === "done" ? (
              <>
                <h1 className="text-3xl font-display font-extrabold mb-3">You&rsquo;re linked!</h1>
                <p className="text-zinc-300">
                  Go back to Minecraft and type <code className="text-volt">/fm</code> to show everyone your song.
                </p>
                <p className="text-zinc-500 text-sm mt-5">You can close this page.</p>
              </>
            ) : known ? (
              <>
                <h1 className="text-3xl font-display font-extrabold mb-3">Link Minecraft</h1>
                <p className="text-zinc-300 mb-6">
                  Are you <strong className="text-white">{player}</strong>? Then <code className="text-volt">/fm</code>{" "}
                  can show what you&rsquo;re listening to.
                </p>
                {loggedIn ? (
                  <>
                    <button
                      onClick={link}
                      disabled={step === "linking"}
                      className="w-full bg-volt text-plum-950 font-bold rounded-xl py-3.5 hover:brightness-110 disabled:opacity-60 transition flex items-center justify-center gap-2"
                    >
                      {step === "linking" && <Loader2 className="w-5 h-5 animate-spin" />}
                      {step === "linking" ? "Linking..." : `Link as ${session?.user.name}`}
                    </button>
                    <button
                      onClick={() => logIn(loginWithDiscord)}
                      className="mt-4 text-sm text-zinc-400 hover:text-white transition-colors"
                    >
                      Not you? Use another account
                    </button>
                  </>
                ) : (
                  <div className="space-y-3">
                    <button
                      onClick={() => logIn(loginWithDiscord)}
                      className="w-full bg-[#5865F2] hover:bg-[#4752C4] font-bold rounded-xl py-3.5 transition-colors"
                    >
                      Log in with Discord
                    </button>
                    <button
                      onClick={() => logIn(loginWithLastfm)}
                      className="w-full bg-white/5 hover:bg-white/10 border border-white/10 font-bold rounded-xl py-3.5 transition-colors"
                    >
                      Log in with Last.fm
                    </button>
                  </div>
                )}
                <p className="flex items-start gap-2 text-left text-xs text-zinc-400 mt-7">
                  <ShieldCheck className="w-4 h-4 shrink-0 text-emerald-400" />
                  The server only gets your public DJ Scratch profile. Only link a player that is yours.
                </p>
              </>
            ) : (
              <>
                <h1 className="text-3xl font-display font-extrabold mb-3">Link Minecraft</h1>
                <p className="text-zinc-300 mb-6">
                  Type <code className="text-volt">/fm login</code> in Minecraft and click the link, or enter its code here.
                </p>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const typed = code.trim();
                    if (!typed) return;
                    setStep("loading");
                    setProblem("");
                    void lookUp(typed).then((found) => show(typed, found));
                  }}
                  className="flex gap-2"
                >
                  <input
                    value={code}
                    onChange={(e) => setCode(e.target.value.toUpperCase())}
                    aria-label="Code from Minecraft"
                    placeholder="ABCD-EFGH"
                    maxLength={9}
                    autoComplete="off"
                    className="min-w-0 flex-1 bg-plum-950 border border-white/15 rounded-xl px-4 py-3 text-center font-mono tracking-widest placeholder:text-zinc-600 focus:outline-none focus:border-volt/60"
                  />
                  <button className="bg-volt text-plum-950 font-bold rounded-xl px-5 hover:brightness-110 transition">Next</button>
                </form>
              </>
            )}

            {problem && (
              <p role="alert" className="mt-5 bg-red-500/10 border border-red-500/25 text-red-200 text-sm rounded-xl px-4 py-3">
                {problem}
              </p>
            )}
          </>
        )}
      </section>
    </main>
  );
}

export default function LinkMinecraftPage() {
  return (
    <Suspense>
      <LinkMinecraft />
    </Suspense>
  );
}
