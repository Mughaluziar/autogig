import type { Metadata, Viewport } from "next";
import { Plus_Jakarta_Sans, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { Providers } from "./providers";

const sans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const mono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  display: "swap",
});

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
  title: "AutoGig — Every platform. Every payment. One AutoGig.",
  description:
    "Connect Upwork, Fiverr, Freelancer.com and 76 more. Find jobs and gigs, send AI-drafted proposals, invoice clients who pay by card or crypto, and unlock funding to grow.",
  openGraph: {
    type: "website",
    siteName: "AutoGig",
    title: "AutoGig — Every platform. Every payment. One AutoGig.",
    description: "Find work on every platform, get paid by card or crypto, and unlock funding to grow your freelance business.",
  },
  twitter: { card: "summary_large_image", title: "AutoGig", description: "Every platform. Every payment. One AutoGig." },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <body className="font-sans antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
