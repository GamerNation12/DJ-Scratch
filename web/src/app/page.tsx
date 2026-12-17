import type { Metadata } from "next";
import HomeClient from "@/components/HomeClient";
import { FAQ_ITEMS } from "@/lib/faq";

const BASE = "https://dj-scratch.is-a-fullstack.dev";

export const metadata: Metadata = {
  title: { absolute: "DJ Scratch | Last.fm & Spotify Stats Discord Bot" },
  description:
    "DJ Scratch is a free Last.fm & Spotify stats Discord bot. See now-playing cards, server crowns, leaderboards, weekly recaps and shareable music stats without leaving Discord.",
  alternates: { canonical: BASE },
  openGraph: {
    title: "DJ Scratch | Last.fm & Spotify Stats Discord Bot",
    description:
      "Free Last.fm & Spotify stats Discord bot with now-playing cards, server crowns, leaderboards, recaps and shareable music stats.",
    url: BASE,
    siteName: "DJ Scratch",
    type: "website",
    locale: "en_US",
    images: [
      {
        url: `${BASE}/logo.png?v=2`,
        width: 1024,
        height: 1024,
        alt: "DJ Scratch Logo",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "DJ Scratch | Last.fm & Spotify Stats Discord Bot",
    description:
      "Free Last.fm & Spotify stats Discord bot with now-playing cards, server crowns, leaderboards, recaps and shareable music stats.",
    images: [`${BASE}/logo.png?v=2`],
  },
};

// Mirrors the visible FAQ section in HomeClient so the rich result matches
// the page content.
const FAQ_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "FAQPage",
  mainEntity: FAQ_ITEMS.map(({ q, a }) => ({
    "@type": "Question",
    name: q,
    acceptedAnswer: { "@type": "Answer", text: a },
  })),
};

// Server-rendered SEO block so Googlebot sees real HTML content even though
// HomeClient is client-side rendered. Mirrors the visible hero + FAQ text.
// Visually hidden but kept in the DOM for crawlers.
const SEOMeta: React.ReactNode = (
  <section
    style={{
      position: "absolute",
      width: 1,
      height: 1,
      padding: 0,
      margin: -1,
      overflow: "hidden",
      clip: "rect(0, 0, 0, 0)",
      whiteSpace: "nowrap",
      border: 0,
    }}
  >
    <h1>DJ Scratch | Last.fm & Spotify Stats Discord Bot</h1>
    <p>
      DJ Scratch is a free Last.fm and Spotify stats Discord bot. Connect your
      Last.fm or Spotify account and get live now-playing cards, server
      crowns, leaderboards, weekly recaps, and shareable music stats — all
      inside Discord.
    </p>
    <p>
      Features include deep Last.fm integration, interactive bot avatars, server
      leaderboards, music suggestions, privacy-focused stats, Spotify rich data,
      lightning-fast commands, shareable music cards, weekly and monthly recaps,
      and badges.
    </p>
    <p>
      Join thousands of Last.fm users across hundreds of Discord servers using
      the bot right now. Add DJ Scratch to your server to get started.
    </p>
    {FAQ_ITEMS.map((item) => (
      <div key={item.q}>
        <h3>{item.q}</h3>
        <p>{item.a}</p>
      </div>
    ))}
  </section>
);

export default function Home() {
  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify(FAQ_JSON_LD).replace(/</g, "\\u003c"),
        }}
      />
      {SEOMeta}
      <HomeClient />
    </>
  );
}
