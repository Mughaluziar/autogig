import { cn } from "@/lib/utils";

/**
 * A marketplace's mark: its brand colour with a short monogram, so a list of profiles reads at a glance without
 * shipping third-party logo files. Ids match backend/app/accounts/platforms.py; names are matched too, for rows saved
 * by name. Unknown platforms get initials on a neutral tile.
 */
const MARKS: Record<string, { bg: string; glyph: string; fg?: string }> = {
  upwork: { bg: "#14A800", glyph: "Up" },
  fiverr: { bg: "#1DBF73", glyph: "fi" },
  linkedin: { bg: "#0A66C2", glyph: "in" },
  reddit: { bg: "#FF4500", glyph: "r/" },
  facebook: { bg: "#0866FF", glyph: "f" },
  twitter: { bg: "#0F1419", glyph: "X" },
  x: { bg: "#0F1419", glyph: "X" },
  shopify: { bg: "#5E8E3E", glyph: "S" },
  freelancer: { bg: "#29B2FE", glyph: "F" },
  toptal: { bg: "#204ECF", glyph: "T" },
  contra: { bg: "#111111", glyph: "C" },
  peopleperhour: { bg: "#F26B21", glyph: "PH" },
  guru: { bg: "#4A79C6", glyph: "G" },
  weworkremotely: { bg: "#1F2D3D", glyph: "WR" },
  dribbble: { bg: "#EA4C89", glyph: "Dr" },
  behance: { bg: "#1769FF", glyph: "Bē" },
  github: { bg: "#24292F", glyph: "GH" },
};

const BY_NAME: Record<string, string> = {
  "upwork": "upwork", "fiverr": "fiverr", "linkedin": "linkedin", "reddit": "reddit", "facebook marketplace": "facebook",
  "facebook": "facebook", "x / twitter": "twitter", "twitter": "twitter", "x": "x", "shopify": "shopify",
  "freelancer.com": "freelancer", "freelancer": "freelancer", "toptal": "toptal", "contra": "contra",
  "peopleperhour": "peopleperhour", "guru": "guru", "we work remotely": "weworkremotely", "dribbble": "dribbble",
  "behance": "behance", "github": "github",
};

export function platformMark(idOrName: string) {
  const key = (idOrName || "").trim().toLowerCase();
  return MARKS[key] ?? MARKS[BY_NAME[key] ?? ""] ?? null;
}

export function PlatformLogo({ platform, name, size = 40, className }: { platform: string; name?: string; size?: number; className?: string }) {
  const mark = platformMark(platform) ?? platformMark(name ?? "");
  const label = name || platform;
  const glyph = mark?.glyph ?? label.replace(/[^A-Za-z0-9 ]/g, "").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  return (
    <span aria-hidden
      className={cn("relative inline-flex shrink-0 select-none items-center justify-center overflow-hidden rounded-xl font-bold tracking-tight shadow-sm ring-1 ring-inset ring-black/10 dark:ring-white/15",
        !mark && "bg-muted text-muted-foreground", className)}
      style={{ width: size, height: size, fontSize: Math.round(size * (glyph.length > 1 ? 0.36 : 0.46)), ...(mark ? { background: mark.bg, color: mark.fg ?? "#fff" } : {}) }}>
      <span className="pointer-events-none absolute inset-0 bg-gradient-to-br from-white/25 via-transparent to-black/10" />
      <span className="relative leading-none">{glyph}</span>
    </span>
  );
}
