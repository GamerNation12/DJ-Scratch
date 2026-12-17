"use client";

import Link from "next/link";
import { useState, useEffect } from "react";

export const metadata = {
  title: "Something broke | DJ Scratch",
  description: "The page failed to load. Try refreshing or head back home.",
  robots: { noindex: true },
};

const NOTES = ["♪", "♫", "♬", "♭", "♯", "♩", "♢", "♡"];

// Randomly picked roast variants so it's never the same twice.
const ROASTS = [
  {
    headline: "You broke the page. Impressive.",
    body: "Most people just click links. You went full chaos mode. Take a bow — then hit refresh.",
  },
  {
    headline: "Error: Your luck ran out.",
    body: "The page crashed harder than a DJ Scratch bot at 3 AM. Refresh and try again.",
  },
  {
    headline: "Something broke — and it was probably you.",
    body: "OK, maybe it was us. Either way, hit Try Again and pretend this never happened.",
  },
  {
    headline: "The beat dropped... and never came back.",
    body: "Page crashed. You didn't. Refresh and reclaim your dignity.",
  },
  {
    headline: "404: Sanity not found.",
    body: "You broke the internet (or at least this page). Click Try Again to start over.",
  },
];

// Pick one roast on mount so it rotates across visits.
function useRoast() {
  const [roast] = useState(() => ROASTS[Math.floor(Math.random() * ROASTS.length)]);
  return roast;
}

// Floating music notes that drift up and fade.
function FloatingNotes() {
  const [notes, setNotes] = useState<{ id: number; x: number; y: number; char: string; delay: number; dur: number }[]>([]);

  useEffect(() => {
    let raf: number;
    const tick = () => {
      setNotes((prev) => {
        const now = [...prev];
        if (Math.random() < 0.15) {
          now.push({
            id: Date.now() + Math.random(),
            x: Math.random() * 100,
            y: 100,
            char: NOTES[Math.floor(Math.random() * NOTES.length)],
            delay: Math.random() * 2,
            dur: 3 + Math.random() * 4,
          });
        }
        return now
          .map((n) => ({ ...n, y: n.y - 0.5 }))
          .filter((n) => n.y > -20);
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden z-0" aria-hidden="true">
      {notes.map((n) => (
        <div
          key={n.id}
          className="absolute text-candy/40 text-2xl font-display select-none"
          style={{
            left: `${n.x}%`,
            top: `${n.y}%`,
            animation: `floatUp ${n.dur}s ${n.delay}s linear forwards`,
            opacity: 0,
          }}
        >
          {n.char}
        </div>
      ))}
    </div>
  );
}

// Spinning vinyl record behind the error.
function Vinyl() {
  return (
    <div className="relative z-0 flex items-center justify-center">
      <div
        className="w-64 h-64 rounded-full border-4 border-candy/20 bg-plum-900/60 shadow-[0_0_80px_rgba(255,47,179,0.25)] animate-spin-slow"
        style={{ animationDuration: "6s" }}
      >
        {/* center label */}
        <div className="absolute inset-0 flex items-center justify-center">
          <div className="w-16 h-16 rounded-full border-2 border-white/10 bg-candy/10 flex items-center justify-center text-candy font-display font-extrabold text-2xl">
            💥
          </div>
        </div>
        {/* outer groove rings */}
        <div className="absolute inset-0 rounded-full border border-white/5 animate-[pulse_4s_infinite]" />
        <div className="absolute inset-[10%] rounded-full border border-white/3 animate-[pulse_6s_infinite]" />
        <div className="absolute inset-[20%] rounded-full border border-white/2 animate-[pulse_8s_infinite]" />
        {/* needle */}
        <div
          className="absolute left-1/2 top-[-15%] w-1 h-12 bg-candy rotate-[-15deg] origin-top-left"
          style={{ transformOrigin: "top left" }}
        />
      </div>
    </div>
  );
}

export default function Error({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const roast = useRoast();
  const [roastOpen, setRoastOpen] = useState(false);

  return (
    <div className="min-h-screen bg-plum-950 text-white flex flex-col items-center justify-center relative overflow-hidden">
      {/* Background blobs */}
      <div className="absolute top-[-10%] left-[-10%] w-96 h-96 bg-candy/15 rounded-full blur-[128px] animate-blob" style={{ animationDelay: "0s" }} />
      <div className="absolute bottom-[-10%] right-[-10%] w-80 h-80 bg-volt/15 rounded-full blur-[128px] animate-blob" style={{ animationDelay: "-5s" }} />
      <div className="absolute top-[20%] right-[-5%] w-64 h-64 bg-grape/15 rounded-full blur-[96px] animate-blob" style={{ animationDelay: "-2s" }} />

      {/* Floating music notes */}
      <FloatingNotes />

      {/* Vinyl + big 💥 */}
      <Vinyl />

      {/* Content */}
      <div className="relative z-10 text-center px-6 space-y-6">
        <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full border-2 border-candy/40 bg-candy/10 text-candy text-xs font-display font-extrabold uppercase tracking-widest animate-shimmer">
          Something broke
        </div>

        <h1 className="font-display text-8xl md:text-10xl font-extrabold tracking-tight text-transparent bg-clip-text bg-gradient-to-r from-white via-candy to-volt animate-shimmer">
          💥
        </h1>

        <p className="text-zinc-300 text-lg md:text-xl max-w-md mx-auto leading-relaxed">
          The page crashed while loading. It&rsquo;s not you — we dropped the beat.
        </p>

        {/* Error reason */}
        <div className="mt-4 p-5 rounded-2xl border border-white/5 bg-white/5 text-zinc-200 text-sm max-w-md mx-auto">
          <p className="font-display font-semibold italic text-candy mb-1">
            Why it failed:
          </p>
          <p className="text-zinc-400 text-xs leading-relaxed break-all">
            {error.message || "Unknown error"}
          </p>
        </div>

        {/* Big clickable roast button */}
        <button
          onClick={() => setRoastOpen(!roastOpen)}
          className={`w-full sm:w-auto px-8 py-4 rounded-2xl border-2 text-candy font-display font-bold uppercase tracking-widest transition-all duration-300 transform hover:scale-105 hover:rotate-[2deg] ${roastOpen ? "bg-candy text-zinc-950 shadow-[0_0_40px_rgba(255,47,179,0.6)]" : "border-candy/40 hover:border-candy hover:bg-candy/10"}`}
        >
          {roastOpen ? "Hide the roast" : "Roast me for breaking the page"}
        </button>

        {roastOpen && (
          <div className="mt-4 p-6 rounded-2xl border border-white/10 bg-white/5 text-zinc-200 animate-fade-in-up animation-delay-100 relative overflow-hidden shadow-[0_0_50px_rgba(255,47,179,0.15)]">
            <div className="absolute inset-0 bg-gradient-to-r from-candy/20 via-transparent to-volt/20 opacity-50 pointer-events-none" />
            <p className="font-display font-semibold italic text-candy mb-2">
              {"\"" + roast.headline + "\""}
            </p>
            <p className="text-zinc-400 text-sm leading-relaxed">
              {roast.body}
            </p>
          </div>
        )}

        <div className="flex flex-col sm:flex-row items-center justify-center gap-4 mt-10">
          <button
            onClick={() => reset()}
            className="px-8 py-4 bg-white text-zinc-950 font-extrabold rounded-2xl text-sm md:text-base hover:scale-105 hover:-rotate-1 transition-all duration-300 shadow-[6px_6px_0_rgba(255,47,179,0.9)] border-2 border-black flex items-center gap-2"
          >
            <span>Try again</span>
            <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><path d="M1 4v16l7-3-7-3"/><path d="M3 4h18v2H3z"/></svg>
          </button>
          <Link
            href="/"
            className="px-8 py-4 bg-plum-900 hover:bg-candy/20 text-candy font-bold rounded-2xl text-sm md:text-base border-2 border-candy/40 hover:border-candy hover:border-candy/80 transition-all duration-300 flex items-center gap-2"
          >
            Back Home
          </Link>
        </div>

        <p className="mt-8 text-xs text-zinc-500 tracking-widest uppercase">
          DJ Scratch &middot; Last.fm &amp; Spotify Stats Discord Bot
        </p>
      </div>
    </div>
  );
}
