import { BriefcaseBusiness, Check, FileText, Inbox, Radar, Search, ShieldCheck, Sparkles } from "lucide-react";

/* Marketing illustrations for the landing page. Everything drawn here is an example, and says so where it shows listings. */

function Float({ className, delay = 0, children }: { className: string; delay?: number; children: React.ReactNode }) {
  return <div className={`absolute ${className}`}><div className="animate-radar-drift" style={{ animationDelay: `${delay}s` }}>{children}</div></div>;
}

const glass = "rounded-2xl border border-white/10 bg-[#120f22]/85 shadow-[0_20px_50px_-20px_rgba(0,0,0,0.8)] backdrop-blur";

/** Job Radar: a sweeping beam, pulsing blips and three opportunity cards. */
export function RadarArt() {
  const blips = [["22%", "30%", 0], ["68%", "24%", 0.8], ["74%", "64%", 1.6], ["30%", "70%", 2.1]] as const;
  return (
    <div className="relative mx-auto aspect-square w-full max-w-[34rem]" role="img" aria-label="Illustration: a radar finding roles that match your skills">
      <div aria-hidden className="absolute inset-[6%] rounded-full bg-[radial-gradient(circle,rgba(34,211,238,0.22),rgba(124,58,237,0.10)_55%,transparent_72%)] blur-xl" />
      <div aria-hidden className="absolute inset-[9%] overflow-hidden rounded-full border border-cyan-300/30 bg-[#08121c]/70">
        {[0, 1, 2].map((i) => <span key={i} className="absolute rounded-full border border-cyan-300/20" style={{ inset: `${(i + 1) * 15}%` }} />)}
        <span className="absolute inset-x-0 top-1/2 h-px bg-cyan-300/15" /><span className="absolute inset-y-0 left-1/2 w-px bg-cyan-300/15" />
        <div className="animate-radar-sweep absolute inset-0 rounded-full [background:conic-gradient(from_0deg,rgba(34,211,238,0.5),rgba(34,211,238,0)_28%,transparent_100%)]" />
        <span className="absolute left-1/2 top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-cyan-300 shadow-[0_0_24px_6px_rgba(34,211,238,0.7)]" />
        {blips.map(([left, top, d], i) => <span key={i} className="animate-radar-blip absolute size-2.5 rounded-full bg-emerald-300 shadow-[0_0_14px_3px_rgba(110,231,183,0.7)]" style={{ left, top, animationDelay: `${d}s` }} />)}
      </div>
      <Float className="left-[-2%] top-[8%] w-[56%] sm:left-0" delay={0.3}>
        <div className={`${glass} p-3.5`}><p className="text-[11px] font-medium text-cyan-300">Remote · Full time</p><p className="mt-0.5 text-sm font-semibold">Frontend engineer</p><div className="mt-2 flex items-center gap-2"><span className="rounded-full bg-emerald-400/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">92% match</span><span className="text-[11px] text-muted-foreground">React · TypeScript</span></div></div>
      </Float>
      <Float className="bottom-[10%] right-[-2%] w-[54%] sm:right-0" delay={1.4}>
        <div className={`${glass} p-3.5`}><p className="text-[11px] font-medium text-cyan-300">Remote · Contract</p><p className="mt-0.5 text-sm font-semibold">UI developer</p><div className="mt-2 flex items-center gap-2"><span className="rounded-full bg-emerald-400/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">87% match</span><span className="text-[11px] text-muted-foreground">Design systems</span></div></div>
      </Float>
      <Float className="right-[2%] top-[2%] hidden w-[34%] sm:block" delay={2.2}>
        <div className={`${glass} flex items-center gap-2 px-3 py-2.5`}><Radar className="size-4 text-cyan-300" /><span className="text-xs font-semibold">3 new matches</span></div>
      </Float>
      <p className="absolute -bottom-1 left-1/2 -translate-x-1/2 text-[11px] text-muted-foreground">Example listings</p>
    </div>
  );
}

/** Gig Radar: a skill-match ring with skill chips and gig cards. */
export function GigArt() {
  const R = 78, C = 2 * Math.PI * R, pct = 0.94;
  const skills: [string, boolean][] = [["React", true], ["Figma", true], ["TypeScript", true], ["Shopify (gap)", false]];
  return (
    <div className="relative mx-auto w-full max-w-[34rem] py-6" role="img" aria-label="Illustration: a freelance gig scored against your skills">
      <div aria-hidden className="absolute inset-0 -z-10 rounded-[2.5rem] bg-[radial-gradient(ellipse_at_30%_20%,rgba(217,70,239,0.22),transparent_60%),radial-gradient(ellipse_at_80%_90%,rgba(124,58,237,0.25),transparent_60%)]" />
      <div className="grid items-center gap-4 sm:grid-cols-[auto_1fr] sm:gap-6">
        <div className="relative mx-auto size-56 shrink-0">
          <svg viewBox="0 0 180 180" className="size-full -rotate-90">
            <defs><linearGradient id="gigring" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stopColor="#d946ef" /><stop offset="100%" stopColor="#7c3aed" /></linearGradient></defs>
            <circle cx="90" cy="90" r={R} fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="12" />
            <circle cx="90" cy="90" r={R} fill="none" stroke="url(#gigring)" strokeWidth="12" strokeLinecap="round" strokeDasharray={C} strokeDashoffset={C * (1 - pct)} />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center"><span className="text-4xl font-black">94<span className="text-xl">%</span></span><span className="text-xs text-muted-foreground">skill match</span></div>
        </div>
        <ul className="grid grid-cols-2 gap-2">
          {skills.map(([s, on]) => (
            <li key={s} className={`flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-medium ${on ? "border-fuchsia-400/40 bg-fuchsia-400/10 text-fuchsia-100" : "border-white/10 text-muted-foreground"}`}>
              {on ? <Check className="size-3.5 text-fuchsia-300" /> : <span className="size-3.5 rounded-full border border-white/20" />}{s}
            </li>
          ))}
        </ul>
      </div>
      <div className="mt-6 grid gap-3 sm:grid-cols-2">
        <div className="animate-radar-drift"><div className={`${glass} p-4`}><div className="flex items-center gap-2"><BriefcaseBusiness className="size-4 text-fuchsia-300" /><p className="text-sm font-semibold">Dashboard redesign</p></div><p className="mt-2 text-xl font-bold">$2,500 <span className="text-xs font-normal text-muted-foreground">fixed price</span></p><p className="mt-2 inline-block rounded-full bg-fuchsia-400/15 px-2.5 py-0.5 text-[11px] font-semibold text-fuchsia-200">Proposal drafted</p></div></div>
        <div className="animate-radar-drift" style={{ animationDelay: "1.5s" }}><div className={`${glass} p-4`}><div className="flex items-center gap-2"><BriefcaseBusiness className="size-4 text-violet-300" /><p className="text-sm font-semibold">Store migration</p></div><p className="mt-2 text-xl font-bold">$45 <span className="text-xs font-normal text-muted-foreground">an hour</span></p><p className="mt-2 inline-block rounded-full bg-violet-400/15 px-2.5 py-0.5 text-[11px] font-semibold text-violet-200">Saved</p></div></div>
      </div>
      <p className="mt-3 text-center text-[11px] text-muted-foreground">Example gigs</p>
    </div>
  );
}

/** The AI workforce: a glowing core with five helpers orbiting it. */
export function WorkforceArt() {
  const nodes = [[Search, "Find"], [FileText, "Draft"], [ShieldCheck, "Track"], [Inbox, "Reply"], [Sparkles, "Tidy"]] as const;
  return (
    <div className="relative mx-auto aspect-square w-full max-w-[30rem]" role="img" aria-label="Illustration: AI helpers working around you">
      <div aria-hidden className="absolute inset-[10%] rounded-full bg-[radial-gradient(circle,rgba(124,58,237,0.45),rgba(34,211,238,0.12)_55%,transparent_70%)] blur-2xl" />
      <div aria-hidden className="absolute inset-[12%] rounded-full border border-white/10" /><div aria-hidden className="absolute inset-[27%] rounded-full border border-white/10" />
      <div className="absolute left-1/2 top-1/2 flex size-24 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-3xl bg-gradient-to-br from-violet-500 to-fuchsia-600 shadow-[0_0_60px_10px_rgba(124,58,237,0.5)]"><Sparkles className="size-10 text-white" /></div>
      <div className="animate-radar-orbit absolute inset-0">
        {nodes.map(([Icon, label], i) => {
          const a = (i / nodes.length) * 2 * Math.PI - Math.PI / 2, x = 50 + 40 * Math.cos(a), y = 50 + 40 * Math.sin(a);
          return (
            <div key={label} className="absolute -translate-x-1/2 -translate-y-1/2" style={{ left: `${x}%`, top: `${y}%` }}>
              <div className="animate-radar-orbit [animation-direction:reverse]"><div className={`${glass} flex size-16 flex-col items-center justify-center gap-0.5 sm:size-20`}><Icon className="size-5 text-cyan-300" /><span className="text-xs font-medium">{label}</span></div></div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
