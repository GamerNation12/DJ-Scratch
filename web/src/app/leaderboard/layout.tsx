import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "DJ Scratch Listener Leaderboard",
  description: "Explore DJ Scratch listener rankings by scrobbles and artists across the music community.",
  alternates: { canonical: "https://dj-scratch.is-a-fullstack.dev/leaderboard" },
  openGraph: {
    title: "DJ Scratch Listener Leaderboard",
    description: "Listener rankings by scrobbles and artists across the DJ Scratch community.",
    url: "https://dj-scratch.is-a-fullstack.dev/leaderboard",
  },
};

export default function LeaderboardLayout({ children }: { children: React.ReactNode }) {
  return children;
}
