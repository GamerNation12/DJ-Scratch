"use client";

import Link from "next/link";
import { useState, useEffect } from "react";

export const metadata = {
  title: "404 — Page Not Found | DJ Scratch",
  description: "The page you're looking for isn't here. Head back home and keep the music going.",
  robots: { noindex: true },
};

const NOTES = ["♪", "♫", "♬", "♭", "♯", "♩", "♢", "♡"];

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

// Spinning vinyl record behind the 404.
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
            404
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

export default function NotFound() {
  return (
    <div className="min-h-screen bg-plum-950 text-white flex flex-col items-center justify-center relative overflow-hidden">
      {/* Background blobs */}
      <div className="absolute top-[-10%] left-[-10%] w-96 h-96 bg-candy/15 rounded-full blur-[128px] animate-blob" style={{ animationDelay: "0s" }} />
      <div className="absolute bottom-[-10%] right-[-10%] w-80 h-80 bg-volt/15 rounded-full blur-[128px] animate-blob" style={{ animationDelay: "-5s" }} />
      <div className="absolute top-[20%] right-[-5%] w-64 h-64 bg-grape/15 rounded-full blur-[96px] animate-blob" style={{ animationDelay: "-2s" }} />

      {/* Floating music notes */}
      <FloatingNotes />

      {/* Vinyl + big 404 */}
      <Vinyl />

      {/* Content */}
      <div className="relative z-10 text-center px-6 space-y-6">
        <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full border-2 border-candy/40 bg-candy/10 text-candy text-xs font-display font-extrabold uppercase tracking-widest animate-shimmer">
          Oops
        </div>

        <h1 className="font-display text-8xl md:text-10xl font-extrabold tracking-tight text-transparent bg-clip-text bg-gradient-to-r from-white via-candy to-volt animate-shimmer">
          404
        </h1>

        <p className="text-zinc-300 text-lg md:text-xl max-w-md mx-auto leading-relaxed">
          This track isn&rsquo;t playing anymore. The page you&rsquo;re looking for
          doesn&rsquo;t exist (or went on an extended tour).
        </p>

        {/* Spoiler roast */}
        <details className="mt-6 flex flex-col items-center gap-3 cursor-pointer select-none group">
          <summary
            className="inline-flex items-center gap-2 px-5 py-2 rounded-full border border-candy/30 bg-candy/5 text-candy/70 text-xs font-display font-bold uppercase tracking-widest hover:bg-candy/20 hover:text-candy transition-colors duration-200 list-none"
            style={{ WebkitAppearance: "none", appearance: "none" }}
          >
            <span>Why did you end up here?</span>
            <svg className="w-4 h-4 rotate-0 transition-transform duration-300 group-open:rotate-180" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth="2.5"><path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7"/></svg>
          </summary>
          <div className="mt-3 p-5 rounded-2xl border border-white/5 bg-white/5 text-zinc-200 text-sm leading-relaxed animate-fade-in-up animation-delay-100 relative overflow-hidden">
            <div className="absolute inset-0 bg-gradient-to-r from-candy/10 via-transparent to-volt/10 opacity-0 group-hover:opacity-100 transition-opacity duration-300 pointer-events-none" />
            <p className="font-display font-semibold italic text-candy/80 mb-2">
              {"\"You clicked something that doesn't exist. Classic.\""}
            </p>
            <p className="text-zinc-400 text-xs leading-relaxed">
              Honestly, did you just mash your keyboard and hit enter? Even your
              scrobbles are more intentional than this URL.
            </p>
          </div>
        </details>

        <div className="flex flex-col sm:flex-row items-center justify-center gap-4 mt-10">
          <Link
            href="/"
            className="px-8 py-4 bg-white text-zinc-950 font-extrabold rounded-2xl text-sm md:text-base hover:scale-105 hover:-rotate-1 transition-all duration-300 shadow-[6px_6px_0_rgba(255,47,179,0.9)] border-2 border-black flex items-center gap-2"
          >
            <span>Back Home</span>
            <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>
          </Link>
          <Link
            href="/commands"
            className="px-8 py-4 bg-plum-900 hover:bg-candy/20 text-candy font-bold rounded-2xl text-sm md:text-base border-2 border-candy/40 hover:border-candy/80 transition-all duration-300 flex items-center gap-2"
          >
            Browse Commands
          </Link>
        </div>

        <p className="mt-8 text-xs text-zinc-500 tracking-widest uppercase">
          DJ Scratch &middot; Last.fm &amp; Spotify Stats Discord Bot
        </p>
      </div>
    </div>
  );
}
