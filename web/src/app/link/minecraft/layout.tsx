import type { Metadata } from "next";

const title = "Link Minecraft";
const description = "Show what you're listening to in Minecraft with /fm.";

export const metadata: Metadata = {
  title,
  description,
  robots: { index: false, follow: false },
  openGraph: { title, description },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <>{children}</>;
}
