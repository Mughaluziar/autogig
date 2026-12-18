import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Providers } from "./providers";

const SITE = process.env.NEXT_PUBLIC_SITE_URL ?? "https://autogig.com";

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f5f6f8" },
    { media: "(prefers-color-scheme: dark)", color: "#0c0c10" },
  ],
};

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  // Each page names its own address on the official domain, also when served from the *.vercel.app fallback.
  alternates: { canonical: "./" },
  title: "AutoGig — Agent Fleet, Job Radar and Gig Radar",
  description:
    "Find matching jobs and projects, prepare proposals with Agent Fleet, and track your work in one workspace.",
  openGraph: {
    type: "website",
    siteName: "AutoGig",
    title: "AutoGig — Agent Fleet, Job Radar and Gig Radar",
    description: "Find matching jobs and projects, prepare proposals with Agent Fleet, and track your work.",
  },
  twitter: { card: "summary_large_image", title: "AutoGig", description: "Agent Fleet, Job Radar and Gig Radar." },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="font-sans antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
