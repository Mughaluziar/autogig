"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Compass,
  Loader2,
  Minimize2,
  Move,
  Pause,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { apiCall, API_URL } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { useFloatingDockHidden } from "@/lib/floating-dock";

const STORAGE_MINIMIZED = "ag-mascot-minimized";
const STORAGE_ANIMATIONS = "ag-mascot-animations";
const STORAGE_ONBOARDED = "ag-mascot-onboarded";

type Mood = "idle" | "happy" | "blink" | "jump" | "thinking";

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  error?: boolean;
};

type ContextConfig = {
  label: string;
  tip: string;
  prompts: string[];
};

const ONBOARDING_STEPS = [
  {
    title: "1. Find Work & Job Radar",
    body: "Use Job Radar and Gigs to scan curated opportunities scored against your skills, rate, and preferences.",
    prompt: "How do I get the best matches on Job Radar?",
  },
  {
    title: "2. AI Agents & Proposals",
    body: "Let AI draft tailored proposals and manage workflows in Agent Fleet—nothing is sent without your approval.",
    prompt: "How do AI proposal drafts and approvals work?",
  },
  {
    title: "3. Money & Protection Center",
    body: "Track invoices, payouts, and order protection coverage from your Money and Capital dashboards.",
    prompt: "How does AutoGig order protection work?",
  },
];

// Guests never reach an AI provider: these scripted answers are all they get.
const GUEST_ANSWERS: Record<string, string> = {
  [ONBOARDING_STEPS[0].prompt]:
    "Save your skills on Job Radar, then scan. Results are ranked by how well they fit you, and you can save searches.",
  [ONBOARDING_STEPS[1].prompt]:
    "AutoGig drafts proposals for you to review. Agent Fleet shows every step, and nothing is sent without your approval.",
  [ONBOARDING_STEPS[2].prompt]:
    "Order protection is currently a simulation: you can explore tiers and claims, but no real money moves.",
};

/** The only page context the server accepts: a section name, never the path or anything in it. */
function sectionFor(pathname: string): string {
  if (/^\/dashboard\/(job-radar|gigs)/.test(pathname)) return "work";
  if (/^\/dashboard\/(agents|automation)/.test(pathname)) return "agents";
  if (/^\/dashboard\/(money|banking|capital|treasury|crypto-pools)/.test(pathname)) return "money";
  if (pathname.startsWith("/freelancer")) return "freelancer";
  if (pathname.startsWith("/investor")) return "investor";
  if (pathname.startsWith("/dashboard")) return "command";
  return "other";
}

/** Pages where nothing may float over the controls: payments, sign-in forms, and Agent Fleet (it has its own Copilot). */
const HIDDEN_ON = /^\/(dashboard\/agents|checkout|pay|login|signup|forgot-password|reset-password)(\/|$)/;

function getContextForPath(pathname: string): ContextConfig {
  if (pathname.startsWith("/dashboard/job-radar") || pathname.startsWith("/dashboard/gigs")) {
    return {
      label: "Job Discovery",
      tip: "Tip: Filter by match score and save your top searches to spot high-fit leads faster.",
      prompts: [
        "How should I prioritize high-match leads?",
        "Tips for writing a winning proposal draft",
      ],
    };
  }
  if (pathname.startsWith("/dashboard/agents") || pathname.startsWith("/freelancer/agents") || pathname.startsWith("/dashboard/automation")) {
    return {
      label: "Agent Fleet",
      tip: "Tip: Review guardrails and pending approvals before enabling automated runs.",
      prompts: [
        "Explain agent guardrails & approvals",
        "Which agent template should I start with?",
      ],
    };
  }
  if (
    pathname.startsWith("/dashboard/money") ||
    pathname.startsWith("/dashboard/banking") ||
    pathname.startsWith("/dashboard/capital")
  ) {
    return {
      label: "Finance & Protection",
      tip: "Tip: You can add order protection to eligible new orders within their first 48 hours.",
      prompts: [
        "How do milestone invoices work?",
        "What does order protection cover?",
      ],
    };
  }
  if (pathname.startsWith("/freelancer")) {
    return {
      label: "Freelancer Portal",
      tip: "Tip: Check Open Specs regularly to place competitive bids on scoped agency work.",
      prompts: [
        "How do I bid on open specs?",
        "How are freelancer payouts tracked?",
      ],
    };
  }
  if (pathname.startsWith("/investor")) {
    return {
      label: "Investor Portal",
      tip: "Tip: Compare individual listings and diversified index options in the marketplace.",
      prompts: [
        "How does marketplace investing work?",
        "Where can I track my portfolio?",
      ],
    };
  }
  if (pathname.startsWith("/dashboard")) {
    return {
      label: "Command Center",
      tip: "Tip: Use the top search bar to jump straight to any dashboard module.",
      prompts: [
        "Give me a quick tour of Command Center",
        "Where do I review pending approvals?",
      ],
    };
  }
  return {
    label: "AutoGig Guide",
    tip: "Tip: Ask me anything about AutoGig's AI tools, freelancer portal, or protection features.",
    prompts: [
      "What can AutoGig do for freelancers?",
      "How does AutoGig protect my orders?",
    ],
  };
}

/**
 * Interactive 3D-styled Astro Bot-inspired AI Assistant.
 * Features AI chat for signed-in users (scripted onboarding for guests), contextual suggestions,
 * drag-to-move positioning, minimize/restore, and animation controls.
 */
export function AiMascotButton() {
  const pathname = usePathname() || "/";
  const context = React.useMemo(() => getContextForPath(pathname), [pathname]);
  const { user, demoMode } = useAuth();
  const signedIn = !demoMode && !!API_URL && !!user;
  const openerRef = React.useRef<HTMLButtonElement | null>(null);
  const inputRef = React.useRef<HTMLTextAreaElement | null>(null);

  const [mounted, setMounted] = React.useState(false);
  const [minimized, setMinimized] = React.useState(false);
  const [animationsOn, setAnimationsOn] = React.useState(true);
  const [panelOpen, setPanelOpen] = React.useState(false);
  const [hovered, setHovered] = React.useState(false);
  const [mood, setMood] = React.useState<Mood>("idle");
  const [sparkles, setSparkles] = React.useState(false);
  // Out of the way while the page scrolls down, a field is being typed in (phones), or a sticky action bar needs the
  // corner (lib/floating-dock.ts). An open chat stays put.
  const dockHidden = useFloatingDockHidden();

  // Onboarding state
  const [showOnboarding, setShowOnboarding] = React.useState(false);
  const [onboardingStep, setOnboardingStep] = React.useState(0);

  // Chat state
  const [messages, setMessages] = React.useState<ChatMessage[]>([
    {
      id: "welcome",
      role: "assistant",
      content: "Hi! I'm AutoBot ✨ Ask me anything about AutoGig, or pick a quick tip below.",
    },
  ]);
  const [input, setInput] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const messagesEndRef = React.useRef<HTMLDivElement | null>(null);

  // Drag offset relative to default bottom-right anchor (x <= 0 moves left, y <= 0 moves up)
  const [offset, setOffset] = React.useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragging, setDragging] = React.useState(false);
  const dragRef = React.useRef<{
    startX: number;
    startY: number;
    origX: number;
    origY: number;
    moved: boolean;
  } | null>(null);

  React.useEffect(() => {
    setMounted(true);
    try {
      // The full mascot is large enough to cover page controls, so it starts as the small pill and only grows when
      // the visitor opens it (their choice is remembered).
      if (localStorage.getItem(STORAGE_MINIMIZED) !== "0") setMinimized(true);
      const savedAnim = localStorage.getItem(STORAGE_ANIMATIONS);
      if (savedAnim === "0") {
        setAnimationsOn(false);
      } else if (savedAnim === null && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
        setAnimationsOn(false);
      }
      if (!localStorage.getItem(STORAGE_ONBOARDED)) {
        setShowOnboarding(true);
      }
    } catch {
      // Ignore storage errors
    }
  }, []);

  // A conversation belongs to one session: drop it when the account changes or signs out.
  React.useEffect(() => {
    setMessages((prev) => prev.slice(0, 1));
  }, [user?.email]);

  React.useEffect(() => {
    if (!panelOpen) return;
    inputRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setPanelOpen(false);
      openerRef.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [panelOpen]);

  // Scroll chat to newest message
  React.useEffect(() => {
    if (panelOpen) {
      messagesEndRef.current?.scrollIntoView({ behavior: animationsOn ? "smooth" : "auto" });
    }
  }, [messages, panelOpen, sending, animationsOn]);

  // Natural blinking loop when idle and animations are enabled
  React.useEffect(() => {
    if (!animationsOn || minimized) return;
    let blinkTimer: ReturnType<typeof setTimeout>;
    const interval = setInterval(() => {
      setMood((prev) => (prev === "idle" ? "blink" : prev));
      blinkTimer = setTimeout(() => {
        setMood((prev) => (prev === "blink" ? "idle" : prev));
      }, 170);
    }, 4200);
    return () => {
      clearInterval(interval);
      clearTimeout(blinkTimer);
    };
  }, [animationsOn, minimized]);

  // Clamp drag offset if window resizes
  React.useEffect(() => {
    const clamp = () => {
      const maxLeft = Math.max(0, window.innerWidth - 110);
      const maxUp = Math.max(0, window.innerHeight - 130);
      setOffset((prev) => ({
        x: Math.max(-maxLeft, Math.min(0, prev.x)),
        y: Math.max(-maxUp, Math.min(0, prev.y)),
      }));
    };
    window.addEventListener("resize", clamp);
    return () => window.removeEventListener("resize", clamp);
  }, []);

  const toggleMinimized = (next: boolean) => {
    setMinimized(next);
    if (next) setPanelOpen(false);
    try {
      localStorage.setItem(STORAGE_MINIMIZED, next ? "1" : "0");
    } catch {
      // Ignore
    }
  };

  const toggleAnimations = () => {
    setAnimationsOn((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(STORAGE_ANIMATIONS, next ? "1" : "0");
      } catch {
        // Ignore
      }
      return next;
    });
  };

  const completeOnboarding = () => {
    setShowOnboarding(false);
    setOnboardingStep(0);
    try {
      localStorage.setItem(STORAGE_ONBOARDED, "1");
    } catch {
      // Ignore
    }
  };

  const triggerJoy = React.useCallback(() => {
    if (!animationsOn) return;
    setMood("jump");
    setSparkles(true);
    setTimeout(() => setMood("happy"), 650);
    setTimeout(() => {
      setMood((prev) => (prev === "happy" ? "idle" : prev));
      setSparkles(false);
    }, 1500);
  }, [animationsOn]);

  const sendMessage = async (textOverride?: string) => {
    const trimmed = (textOverride ?? input).trim();
    if (!trimmed || sending) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
    };

    const nextHistory = [...messages, userMsg];
    setMessages(nextHistory);
    if (!textOverride) setInput("");

    const reply = (content: string, error = false) =>
      setMessages((prev) => [...prev, { id: `${error ? "e" : "a"}-${Date.now()}`, role: "assistant", content, error }]);

    if (!signedIn) {
      reply(GUEST_ANSWERS[trimmed] ?? "Sign in to ask AutoBot your own questions.");
      return;
    }

    setSending(true);
    setMood("thinking");
    const res = await apiCall<{ reply?: string; detail?: unknown }>("/api/assistant/chat", {
      section: sectionFor(pathname),
      messages: nextHistory
        .filter((m) => !m.error && m.id !== "welcome")
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.content.slice(0, 1000) })),
    });
    if (res?.status === 200 && res.data.reply) {
      reply(res.data.reply);
      triggerJoy();
    } else {
      const detail = typeof res?.data.detail === "string" ? res.data.detail : "";
      // With the AI switched off on the server, the suggested questions still get their built-in answers.
      const builtIn = res?.status === 503 ? GUEST_ANSWERS[trimmed] : undefined;
      if (builtIn) reply(builtIn);
      else reply(
        !res ? "Network error reaching AutoBot. Please check your connection."
          : res.status === 404 ? "AutoBot chat isn't switched on yet."
          : detail || "AutoBot couldn't answer. Please try again.",
        true
      );
      setMood("idle");
    }
    setSending(false);
  };

  const onPointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      origX: offset.x,
      origY: offset.y,
      moved: false,
    };
    setDragging(true);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (!dragRef.current) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
      dragRef.current.moved = true;
    }
    const maxLeft = Math.max(0, window.innerWidth - 110);
    const maxUp = Math.max(0, window.innerHeight - 130);
    setOffset({
      x: Math.max(-maxLeft, Math.min(0, dragRef.current.origX + dx)),
      y: Math.max(-maxUp, Math.min(0, dragRef.current.origY + dy)),
    });
  };

  const onPointerUp = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (!dragRef.current) return;
    const wasMoved = dragRef.current.moved;
    dragRef.current = null;
    setDragging(false);
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      // Ignore
    }
    if (!wasMoved) {
      triggerJoy();
      setPanelOpen((o) => !o);
    }
  };

  if (!mounted || HIDDEN_ON.test(pathname)) return null;
  const tucked = dockHidden && !panelOpen;

  const alignLeft = typeof window !== "undefined" && Math.abs(offset.x) > window.innerWidth / 2;

  if (minimized) {
    return (
      <div
        className={cn("fixed bottom-[max(1rem,env(safe-area-inset-bottom))] right-[max(1rem,env(safe-area-inset-right))] z-40 transition-opacity duration-200 sm:bottom-[max(1.25rem,env(safe-area-inset-bottom))] sm:right-[max(1.25rem,env(safe-area-inset-right))]",
          tucked && "pointer-events-none opacity-0")}
        style={{ transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
        inert={tucked || undefined}
      >
        <button
          type="button"
          onClick={() => {
            toggleMinimized(false);
            setPanelOpen(true);
            triggerJoy();
          }}
          aria-label="Open AutoBot help"
          className={cn(
            "group flex items-center gap-2 rounded-full border border-violet-400/30 bg-card/90 px-3 py-2 text-xs font-medium text-foreground shadow-lg shadow-violet-500/15 backdrop-blur-md transition-all hover:scale-105 hover:border-cyan-400/60 hover:shadow-cyan-500/25 active:scale-95",
            animationsOn && "animate-fade-in"
          )}
        >
          <span className="relative flex size-6 items-center justify-center rounded-full bg-gradient-to-br from-violet-500 to-cyan-400 text-white shadow-inner">
            <AstroMiniHead />
          </span>
          <span className="hidden sm:inline">AutoBot</span>
        </button>
      </div>
    );
  }

  const isHappy = mood === "happy" || hovered;
  const isBlinking = mood === "blink";
  const isJumping = mood === "jump";
  const isThinking = mood === "thinking";
  const currentStep = ONBOARDING_STEPS[onboardingStep];

  return (
    <div
      className={cn("fixed bottom-[max(1rem,env(safe-area-inset-bottom))] right-[max(1rem,env(safe-area-inset-right))] z-40 select-none transition-opacity duration-200 sm:bottom-[max(1.25rem,env(safe-area-inset-bottom))] sm:right-[max(1.25rem,env(safe-area-inset-right))]",
        tucked && "pointer-events-none opacity-0")}
      style={{ transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
      inert={tucked || undefined}
    >
      {/* Interactive AI Chat + Onboarding Panel */}
      {panelOpen && (
        <div
          role="dialog"
          aria-label="AutoBot AI Assistant"
          className={cn(
            "absolute bottom-[88px] max-sm:bottom-0 flex max-h-[min(78dvh,560px)] w-[min(calc(100vw-2rem),24rem)] flex-col overflow-hidden rounded-2xl border border-violet-400/30 bg-card/95 shadow-2xl shadow-violet-500/20 backdrop-blur-xl",
            alignLeft ? "left-0" : "right-0",
            animationsOn && "animate-scale-in"
          )}
        >
          {/* Header */}
          <div className="flex items-center justify-between gap-2 border-b border-border/60 bg-gradient-to-r from-violet-500/10 via-transparent to-cyan-500/10 px-4 py-3">
            <div className="flex items-center gap-2.5">
              <div className="flex size-8 items-center justify-center rounded-xl bg-gradient-to-br from-violet-500 via-violet-500 to-cyan-400 p-1 text-white shadow-md shadow-violet-500/30">
                <AstroMiniHead />
              </div>
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="text-sm font-semibold tracking-tight">AutoBot</span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">
                    <span className="size-1.5 rounded-full bg-emerald-500" />
                    {context.label}
                  </span>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  {signedIn ? "AI help. Don't share private or bank details." : "Guest tour (no AI)"}{" "}
                  <Link href="/legal/privacy" className="underline">Privacy</Link>
                </p>
              </div>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  setShowOnboarding((s) => !s);
                  setOnboardingStep(0);
                }}
                title="Interactive onboarding tour"
                aria-label="Toggle onboarding tour"
                className={cn(
                  "rounded-lg p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground",
                  showOnboarding && "bg-primary/15 text-primary"
                )}
              >
                <Compass className="size-4" />
              </button>
              <button
                type="button"
                onClick={toggleAnimations}
                title={animationsOn ? "Pause animations" : "Play animations"}
                aria-label={animationsOn ? "Pause animations" : "Play animations"}
                className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              >
                {animationsOn ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
              </button>
              <button
                type="button"
                onClick={() => toggleMinimized(true)}
                title="Minimize assistant"
                aria-label="Minimize assistant"
                className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              >
                <Minimize2 className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setPanelOpen(false)}
                aria-label="Close assistant"
                className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>
          </div>

          {/* Interactive Onboarding Card */}
          {showOnboarding && currentStep && (
            <div className="border-b border-violet-500/20 bg-violet-500/5 px-4 py-3">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-primary">
                  Quick Tour · {onboardingStep + 1}/{ONBOARDING_STEPS.length}
                </span>
                <button
                  type="button"
                  onClick={completeOnboarding}
                  className="text-[11px] text-muted-foreground hover:text-foreground"
                >
                  Skip
                </button>
              </div>
              <p className="mt-1 text-xs font-semibold text-foreground">{currentStep.title}</p>
              <p className="mt-0.5 text-[11px] leading-relaxed text-muted-foreground">{currentStep.body}</p>
              <div className="mt-2.5 flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => sendMessage(currentStep.prompt)}
                  disabled={sending}
                  className="inline-flex items-center gap-1 rounded-lg bg-primary/10 px-2.5 py-1 text-[11px] font-medium text-primary transition-colors hover:bg-primary/20 disabled:opacity-50"
                >
                  <Sparkles className="size-3" />
                  Ask AutoBot
                </button>
                <div className="flex items-center gap-1.5">
                  {onboardingStep > 0 && (
                    <button
                      type="button"
                      onClick={() => setOnboardingStep((s) => s - 1)}
                      className="rounded-lg px-2 py-1 text-[11px] text-muted-foreground hover:bg-accent hover:text-foreground"
                    >
                      Back
                    </button>
                  )}
                  {onboardingStep < ONBOARDING_STEPS.length - 1 ? (
                    <button
                      type="button"
                      onClick={() => setOnboardingStep((s) => s + 1)}
                      className="rounded-lg bg-primary px-2.5 py-1 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                    >
                      Next
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={completeOnboarding}
                      className="rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-700"
                    >
                      Done
                    </button>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Contextual Tip Banner */}
          <div className="border-b border-border/50 bg-muted/35 px-4 py-2 text-[11px] text-muted-foreground">
            {context.tip}
          </div>

          {/* Chat Messages */}
          <div role="log" aria-live="polite" aria-label="Conversation" className="min-h-0 flex-1 space-y-2.5 overflow-y-auto px-4 py-3 text-xs">
            {messages.map((m) => (
              <div
                key={m.id}
                className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}
              >
                <div
                  className={cn(
                    "max-w-[88%] rounded-2xl px-3.5 py-2.5 leading-relaxed",
                    m.role === "user"
                      ? "whitespace-pre-wrap rounded-br-sm bg-primary text-primary-foreground"
                      : m.error
                        ? "whitespace-pre-wrap rounded-bl-sm border border-destructive/40 bg-destructive/10 text-destructive"
                        : "rounded-bl-sm border border-border/60 bg-muted/60 text-foreground"
                  )}
                >
                  {m.role === "assistant" && !m.error ? (
                    <FormattedMessage content={m.content} />
                  ) : (
                    m.content
                  )}
                </div>
              </div>
            ))}

            {sending && (
              <div className="flex justify-start">
                <div className="inline-flex items-center gap-2 rounded-2xl rounded-bl-sm border border-border/60 bg-muted/60 px-3 py-2 text-muted-foreground">
                  <Loader2 className="size-3.5 animate-spin text-primary" />
                  <span>Thinking…</span>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Contextual Suggestion Chips (shown before user starts chatting) */}
          {messages.length <= 1 && (
            <div className="flex flex-wrap gap-1.5 border-t border-border/50 bg-muted/20 px-3 py-2">
              {(signedIn ? context.prompts : Object.keys(GUEST_ANSWERS)).map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={sending}
                  onClick={() => sendMessage(prompt)}
                  className="rounded-full border border-violet-400/25 bg-background/80 px-2.5 py-1 text-[11px] text-foreground transition-colors hover:border-primary/50 hover:bg-accent disabled:opacity-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          )}

          {/* Chat Input: signed-in users only */}
          {signedIn ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage();
            }}
            className="flex items-end gap-2 border-t border-border/60 bg-card px-3 py-2.5"
          >
            <textarea
              ref={inputRef}
              maxLength={1000}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage();
                }
              }}
              placeholder="Ask AutoBot anything..."
              aria-label="Message AutoBot"
              className="max-h-24 min-h-[36px] flex-1 resize-none rounded-xl border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
            <button
              type="submit"
              disabled={!input.trim() || sending}
              aria-label="Send message"
              className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm transition-all hover:bg-primary/90 active:scale-95 disabled:pointer-events-none disabled:opacity-50"
            >
              {sending ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
            </button>
          </form>
          ) : (
            <div className="flex gap-2 border-t border-border/60 bg-card px-3 py-2.5 text-xs">
              <Link href="/signup" className="flex-1 rounded-xl bg-primary px-3 py-2 text-center font-medium text-primary-foreground">Create account</Link>
              <Link href="/login" className="flex-1 rounded-xl border border-input px-3 py-2 text-center font-medium">Sign in to chat</Link>
            </div>
          )}

          {/* Footer Utilities */}
          <div className="flex items-center justify-between border-t border-border/50 bg-muted/25 px-3 py-1.5 text-[11px] text-muted-foreground">
            <button
              type="button"
              onClick={() => setOffset({ x: 0, y: 0 })}
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 transition-colors hover:bg-accent hover:text-foreground"
            >
              <RotateCcw className="size-3" />
              Reset spot
            </button>
            <button
              type="button"
              onClick={() =>
                setMessages([
                  {
                    id: "welcome",
                    role: "assistant",
                    content: "Chat cleared! How can I help you next?",
                  },
                ])
              }
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 transition-colors hover:bg-accent hover:text-foreground"
            >
              <Trash2 className="size-3" />
              Clear chat
            </button>
          </div>
        </div>
      )}

      {/* Hover label pill */}
      {hovered && !panelOpen && !dragging && (
        <div
          className={cn(
            "pointer-events-none absolute -top-9 right-0 whitespace-nowrap rounded-full border border-violet-400/30 bg-card/95 px-2.5 py-1 text-[11px] font-medium text-foreground shadow-lg backdrop-blur-md",
            animationsOn && "animate-fade-in"
          )}
        >
          AutoBot · Drag or click
        </div>
      )}

      {/* Main 3D Astro Bot-inspired interactive button */}
      <div className="relative flex flex-col items-center">
        {sparkles && animationsOn && (
          <div className="pointer-events-none absolute -inset-3 flex items-center justify-center">
            <span className="absolute -top-2 left-1 size-2 animate-ping rounded-full bg-cyan-400" />
            <span className="absolute -top-1 right-0 size-2 animate-ping rounded-full bg-violet-400 [animation-delay:120ms]" />
            <span className="absolute bottom-3 -left-2 size-1.5 animate-ping rounded-full bg-sky-300 [animation-delay:220ms]" />
          </div>
        )}

        <button
          type="button"
          ref={openerRef}
          onClick={(e) => {
            // Mouse and touch are handled by the pointer events (they tell a drag from a tap); this is Enter/Space.
            if (e.detail === 0) setPanelOpen((o) => !o);
          }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onMouseEnter={() => setHovered(true)}
          onMouseLeave={() => setHovered(false)}
          aria-label="Open AutoBot AI Assistant"
          aria-expanded={panelOpen}
          className={cn(
            "group relative flex size-16 items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 focus-visible:ring-offset-2 sm:size-[72px]",
            // On phones the panel needs the whole height; the robot steps aside (still focusable, for Escape).
            panelOpen && "max-sm:pointer-events-none max-sm:opacity-0",
            dragging ? "cursor-grabbing scale-105" : "cursor-grab",
            animationsOn && !dragging && !isJumping && "animate-mascot-float",
            animationsOn && isJumping && "animate-mascot-jump"
          )}
        >
          <span
            aria-hidden="true"
            className={cn(
              "pointer-events-none absolute inset-1 rounded-full bg-gradient-to-tr from-violet-500/35 via-violet-500/25 to-cyan-400/40 blur-md transition-opacity duration-300",
              hovered || panelOpen || isThinking ? "opacity-100" : "opacity-70"
            )}
          />

          <AstroBotSvg
            happy={isHappy}
            blinking={isBlinking}
            thinking={isThinking}
            waving={animationsOn && (hovered || isJumping || mood === "happy")}
            animationsOn={animationsOn}
          />

          <span
            aria-hidden="true"
            className="pointer-events-none absolute -bottom-0.5 right-0 flex size-5 items-center justify-center rounded-full border border-white/30 bg-violet-600 text-white opacity-0 shadow-sm transition-opacity duration-200 group-hover:opacity-100"
          >
            <Move className="size-2.5" />
          </span>
        </button>

        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none -mt-1.5 h-2 w-10 rounded-full bg-violet-950/35 blur-[3px] dark:bg-cyan-400/25",
            animationsOn && !dragging && "animate-mascot-shadow",
            panelOpen && "max-sm:opacity-0"
          )}
        />
      </div>
    </div>
  );
}

function AstroBotSvg({
  happy,
  blinking,
  thinking,
  waving,
  animationsOn,
}: {
  happy: boolean;
  blinking: boolean;
  thinking: boolean;
  waving: boolean;
  animationsOn: boolean;
}) {
  return (
    <svg
      viewBox="0 0 80 84"
      className="relative z-10 size-full drop-shadow-[0_6px_12px_rgba(37,99,235,0.28)]"
      aria-hidden="true"
    >
      <defs>
        <radialGradient id="astro-shell" cx="35%" cy="28%" r="70%">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="55%" stopColor="#eef2ff" />
          <stop offset="100%" stopColor="#c7d2fe" />
        </radialGradient>
        <linearGradient id="astro-visor" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#0f172a" />
          <stop offset="100%" stopColor="#020617" />
        </linearGradient>
        <linearGradient id="astro-blue" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#38bdf8" />
          <stop offset="50%" stopColor="#3b82f6" />
          <stop offset="100%" stopColor="#7c3aed" />
        </linearGradient>
        <filter id="astro-glow" x="-30%" y="-30%" width="160%" height="160%">
          <feGaussianBlur stdDeviation="1.4" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      <ellipse
        cx="40"
        cy="74"
        rx="11"
        ry="4"
        fill="#22d3ee"
        opacity={animationsOn ? "0.55" : "0.3"}
      />

      <path d="M40 14 L40 8" stroke="#94a3b8" strokeWidth="2.4" strokeLinecap="round" />
      <circle
        cx="40"
        cy="6.5"
        r={thinking ? "4.6" : "3.8"}
        fill={thinking ? "#22d3ee" : "url(#astro-blue)"}
        filter="url(#astro-glow)"
      />
      <circle cx="38.8" cy="5.4" r="1.1" fill="#e0f2fe" />

      <rect x="10" y="27" width="7" height="16" rx="3.5" fill="url(#astro-blue)" />
      <rect x="63" y="27" width="7" height="16" rx="3.5" fill="url(#astro-blue)" />
      <rect x="11.5" y="30" width="2" height="10" rx="1" fill="#bae6fd" opacity="0.7" />
      <rect x="66.5" y="30" width="2" height="10" rx="1" fill="#bae6fd" opacity="0.7" />

      <rect
        x="24"
        y="52"
        width="32"
        height="20"
        rx="10"
        fill="url(#astro-shell)"
        stroke="#cbd5e1"
        strokeWidth="0.8"
      />
      <rect x="33" y="57" width="14" height="9" rx="4.5" fill="#0f172a" />
      <circle cx="40" cy="61.5" r="2.8" fill="#22d3ee" filter="url(#astro-glow)" />

      <g style={{ transformOrigin: "17px 58px" }} className={cn(waving && "animate-mascot-wave")}>
        <ellipse
          cx="16"
          cy="60"
          rx="5.2"
          ry="4.5"
          fill="url(#astro-shell)"
          stroke="#cbd5e1"
          strokeWidth="0.8"
        />
        <circle cx="15" cy="59" r="1.4" fill="#38bdf8" opacity="0.7" />
      </g>

      <ellipse
        cx="64"
        cy="60"
        rx="5.2"
        ry="4.5"
        fill="url(#astro-shell)"
        stroke="#cbd5e1"
        strokeWidth="0.8"
      />
      <circle cx="65" cy="59" r="1.4" fill="#38bdf8" opacity="0.7" />

      <rect
        x="15"
        y="13"
        width="50"
        height="42"
        rx="20"
        fill="url(#astro-shell)"
        stroke="#cbd5e1"
        strokeWidth="0.9"
      />

      <ellipse cx="32" cy="19" rx="11" ry="3.2" fill="#ffffff" opacity="0.85" />

      <rect x="20" y="21" width="40" height="27" rx="12" fill="url(#astro-visor)" />
      <path
        d="M25 24.5 Q40 22 55 24.5"
        stroke="#94a3b8"
        strokeWidth="1.2"
        strokeLinecap="round"
        fill="none"
        opacity="0.35"
      />

      <g filter="url(#astro-glow)">
        {thinking ? (
          <>
            <circle cx="31" cy="34.5" r="2.3" fill="#22d3ee" />
            <circle cx="40" cy="34.5" r="2.3" fill="#38bdf8" />
            <circle cx="49" cy="34.5" r="2.3" fill="#a78bfa" />
          </>
        ) : blinking ? (
          <>
            <line x1="27" y1="34.5" x2="35" y2="34.5" stroke="#38bdf8" strokeWidth="2.6" strokeLinecap="round" />
            <line x1="45" y1="34.5" x2="53" y2="34.5" stroke="#38bdf8" strokeWidth="2.6" strokeLinecap="round" />
          </>
        ) : happy ? (
          <>
            <path
              d="M27 36 Q31 30 35 36"
              stroke="#22d3ee"
              strokeWidth="2.8"
              strokeLinecap="round"
              fill="none"
            />
            <path
              d="M45 36 Q49 30 53 36"
              stroke="#22d3ee"
              strokeWidth="2.8"
              strokeLinecap="round"
              fill="none"
            />
          </>
        ) : (
          <>
            <ellipse cx="31" cy="34.5" rx="3.8" ry="4.8" fill="#22d3ee" />
            <ellipse cx="49" cy="34.5" rx="3.8" ry="4.8" fill="#22d3ee" />
            <circle cx="32.2" cy="32.8" r="1.3" fill="#e0f2fe" />
            <circle cx="50.2" cy="32.8" r="1.3" fill="#e0f2fe" />
          </>
        )}
      </g>
    </svg>
  );
}

function AstroMiniHead() {
  return (
    <svg viewBox="0 0 24 24" className="size-full" aria-hidden="true">
      <rect x="3" y="5" width="18" height="14" rx="7" fill="#ffffff" />
      <rect x="5.5" y="7.5" width="13" height="9" rx="4.5" fill="#0f172a" />
      <circle cx="9.5" cy="12" r="1.6" fill="#22d3ee" />
      <circle cx="14.5" cy="12" r="1.6" fill="#22d3ee" />
    </svg>
  );
}

function renderInlineFormatting(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-foreground">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={idx} className="rounded bg-background/80 px-1 py-0.5 font-mono text-[11px] text-primary">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function FormattedMessage({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (keyPrefix: string) => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={`${keyPrefix}-list`} className="my-1.5 space-y-1 pl-4 list-disc marker:text-primary">
        {listItems.map((item, idx) => (
          <li key={idx} className="leading-relaxed">
            {renderInlineFormatting(item)}
          </li>
        ))}
      </ul>
    );
    listItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const trimmed = rawLine.trim();
    const bulletMatch = trimmed.match(/^(?:[-*•]|\d+\.)\s+(.*)$/);
    if (bulletMatch) {
      listItems.push(bulletMatch[1]);
      return;
    }

    flushList(`b-${idx}`);

    if (!trimmed) {
      return;
    }

    blocks.push(
      <p key={`p-${idx}`} className="mb-1.5 last:mb-0 leading-relaxed">
        {renderInlineFormatting(trimmed)}
      </p>
    );
  });

  flushList("end");

  return <div className="space-y-1">{blocks}</div>;
}
