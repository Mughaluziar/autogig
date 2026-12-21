"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, Check, Loader2, Play, Radar, RotateCcw } from "lucide-react";
import { cn } from "@/lib/utils";
import { SIGNUP_SKILL_KEY } from "@/lib/landing";

/*
 * The hero's product preview: pick a skill, watch a scan find matches, open one and read the draft.
 * Everything is made up in the browser from the chosen skill and says so; nothing is fetched or sent.
 */
const SKILLS = ["React", "Shopify", "Copywriting", "Logo design", "Python"];
const STEPS = ["Scan", "Match", "Draft"] as const;
const lower = (s: string) => (s === "React" || s === "Shopify" || s === "Python" ? s : s.toLowerCase());

const matchesFor = (skill: string) => [
  { kind: "Gig", title: `${skill} work on a SaaS dashboard`, source: "Freelance project", budget: "$2,500 fixed", score: 94 },
  { kind: "Job", title: `Part-time ${lower(skill)} role on an agency team`, source: "Remote job", budget: "$60–80 an hour", score: 89 },
  { kind: "Gig", title: `${skill} help for a product launch`, source: "Freelance project", budget: "$800 fixed", score: 83 },
];

const draftFor = (skill: string, title: string) =>
  `Hi, I read your post for “${title}”. I do ${lower(skill)} work and can start this week. ` +
  `I would agree the first deliverable with you, share progress early, and keep the scope written down. ` +
  `Could you tell me the deadline you are working to?`;

export function ScanDemo() {
  const [skill, setSkill] = React.useState(SKILLS[0]);
  const [run, setRun] = React.useState(0);
  const [found, setFound] = React.useState(0);
  const [picked, setPicked] = React.useState<number | null>(null);
  const [typed, setTyped] = React.useState(0);
  const matches = matchesFor(skill);
  const draft = picked === null ? "" : draftFor(skill, matches[picked].title);
  const scanning = found < matches.length;
  const step = scanning ? 0 : picked === null ? 1 : 2;

  React.useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setFound(3); return; }
    setFound(0);
    const timers = [1, 2, 3].map((n) => window.setTimeout(() => setFound(n), 500 + n * 450));
    return () => timers.forEach(window.clearTimeout);
  }, [skill, run]);

  React.useEffect(() => {
    if (picked === null) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setTyped(1000); return; }
    setTyped(0);
    const timer = window.setInterval(() => setTyped((n) => n + 4), 24);
    return () => window.clearInterval(timer);
  }, [picked, skill]);

  const restart = (next: string) => { setSkill(next); setPicked(null); setFound(0); setRun((n) => n + 1); };

  return (
    <div id="demo" data-testid="scan-demo" className="relative w-full scroll-mt-24 overflow-hidden rounded-2xl border border-white/10 bg-card shadow-[0_40px_90px_-40px_rgba(124,58,237,0.65)]">
      <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
        <p className="flex items-center gap-2 text-sm font-semibold"><Radar className="size-4 text-cyan-400" /> See how AutoGig works</p>
        <span className="rounded-full border border-amber-300/30 bg-amber-300/10 px-2.5 py-0.5 text-xs font-medium text-amber-200">Simulated demo</span>
      </div>

      <div className="flex flex-wrap gap-1.5 px-4 pt-4" role="group" aria-label="Choose a skill">
        {SKILLS.map((s) => (
          <button key={s} type="button" aria-pressed={s === skill} onClick={() => restart(s)}
            className={cn("rounded-full border px-3 py-1.5 text-xs font-medium transition-colors", s === skill ? "border-primary bg-primary/20 text-foreground" : "text-muted-foreground hover:border-primary/60 hover:text-foreground")}>
            {s}
          </button>
        ))}
      </div>

      <ol className="mx-4 mt-4 grid grid-cols-3 gap-1.5" aria-label="Progress">
        {STEPS.map((label, i) => (
          <li key={label} aria-current={i === step ? "step" : undefined} className="text-xs">
            <span className={cn("mb-1.5 block h-1 rounded-full transition-colors duration-500", i <= step ? "bg-gradient-to-r from-violet-500 to-cyan-400" : "bg-muted")} />
            <span className={i <= step ? "font-medium" : "text-muted-foreground"}>{label}</span>
          </li>
        ))}
      </ol>

      <div className="min-h-[23rem] p-4 sm:min-h-[21rem]" aria-live="polite">
        {picked === null ? (
          <>
            <p className="mb-3 flex items-center gap-2 text-xs text-muted-foreground">
              {scanning ? <><Loader2 className="size-3.5 animate-spin" /> Comparing example listings with “{skill}”</>
                : <><Check className="size-3.5 text-emerald-400" /> 3 example matches. Open one to see a draft.</>}
            </p>
            <ul className="space-y-2">
              {matches.map((m, i) => (
                <li key={m.title} className={cn("transition-all duration-500 motion-reduce:transition-none", i < found ? "opacity-100" : "translate-y-2 opacity-0")}>
                  <button type="button" disabled={i >= found} onClick={() => setPicked(i)}
                    className="group flex w-full items-center gap-3 rounded-xl border bg-background/60 p-3 text-left transition-colors hover:border-primary/70">
                    <span className="flex size-11 shrink-0 flex-col items-center justify-center rounded-lg bg-emerald-400/10 text-emerald-300">
                      <span className="text-sm font-bold leading-none">{m.score}</span><span className="text-[10px] leading-none">match</span>
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium leading-snug">{m.title}</span>
                      <span className="mt-0.5 block text-xs text-muted-foreground">{m.kind}, {m.budget}</span>
                    </span>
                    <ArrowRight className="size-4 shrink-0 text-muted-foreground group-hover:text-foreground" />
                  </button>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <div>
            <p className="text-xs text-muted-foreground">Draft proposal for</p>
            <p className="text-sm font-semibold">{matches[picked].title}</p>
            <p className="mt-3 min-h-[9.5rem] rounded-xl border border-primary/30 bg-primary/5 p-3 text-sm leading-relaxed">{draft.slice(0, typed)}</p>
            <p className="mt-3 flex items-center gap-2 text-xs text-muted-foreground"><Check className="size-3.5 text-emerald-400" /> You edit it and send it yourself on the source site.</p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Link href="/signup" onClick={() => { try { sessionStorage.setItem(SIGNUP_SKILL_KEY, skill); } catch { /* storage blocked */ } }}
                className="inline-flex h-9 items-center gap-2 rounded-lg bg-gradient-to-r from-violet-600 to-fuchsia-600 px-4 text-sm font-semibold text-white">Try it with your skills</Link>
              <button type="button" onClick={() => setPicked(null)} className="inline-flex h-9 items-center gap-2 rounded-lg border px-4 text-sm font-medium"><ArrowRight className="size-4 rotate-180" /> Back to matches</button>
            </div>
          </div>
        )}
      </div>

      <div className="flex items-center justify-between gap-3 border-t px-4 py-3">
        <p className="text-xs text-muted-foreground">Made-up listings. No site is searched and nothing is sent.</p>
        <button type="button" onClick={() => restart(skill)} className="inline-flex shrink-0 items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200">
          {picked === null ? <Play className="size-3.5" /> : <RotateCcw className="size-3.5" />} Scan again
        </button>
      </div>
    </div>
  );
}
