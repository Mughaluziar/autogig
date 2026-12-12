"use client";
import * as React from "react";
import { Minimize2, Move, Pause, Play, RotateCcw, Sparkles, X } from "lucide-react";
import { cn } from "@/lib/utils";

const STORAGE_MINIMIZED = "ag-mascot-minimized";
const STORAGE_ANIMATIONS = "ag-mascot-animations";

type Mood = "idle" | "happy" | "blink" | "jump";

/**
 * Interactive 3D-styled Astro Bot-inspired AI Assistant mascot button.
 * UI-only: provides expressive animations, drag-to-move positioning,
 * minimize/restore, and animation toggle without backend chat functionality.
 */
export function AiMascotButton() {
  const [mounted, setMounted] = React.useState(false);
  const [minimized, setMinimized] = React.useState(false);
  const [animationsOn, setAnimationsOn] = React.useState(true);
  const [panelOpen, setPanelOpen] = React.useState(false);
  const [hovered, setHovered] = React.useState(false);
  const [mood, setMood] = React.useState<Mood>("idle");
  const [sparkles, setSparkles] = React.useState(false);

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
      if (localStorage.getItem(STORAGE_MINIMIZED) === "1") setMinimized(true);
      const savedAnim = localStorage.getItem(STORAGE_ANIMATIONS);
      if (savedAnim === "0") {
        setAnimationsOn(false);
      } else if (savedAnim === null && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
        setAnimationsOn(false);
      }
    } catch {
      // Ignore storage errors
    }
  }, []);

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

  const triggerJoy = React.useCallback(() => {
    if (!animationsOn) return;
    setMood("jump");
    setSparkles(true);
    setTimeout(() => setMood("happy"), 650);
    setTimeout(() => {
      setMood("idle");
      setSparkles(false);
    }, 1500);
  }, [animationsOn]);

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

  if (!mounted) return null;

  // Determine whether popover should align to left or right of the mascot
  const alignLeft = typeof window !== "undefined" && Math.abs(offset.x) > window.innerWidth / 2;

  if (minimized) {
    return (
      <div
        className="fixed bottom-4 right-4 z-40 sm:bottom-5 sm:right-5"
        style={{ transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
      >
        <button
          type="button"
          onClick={() => {
            toggleMinimized(false);
            triggerJoy();
          }}
          aria-label="Restore AI Assistant mascot"
          className={cn(
            "group flex items-center gap-2 rounded-full border border-indigo-400/30 bg-card/90 px-3 py-2 text-xs font-medium text-foreground shadow-lg shadow-indigo-500/15 backdrop-blur-md transition-all hover:scale-105 hover:border-cyan-400/60 hover:shadow-cyan-500/25 active:scale-95",
            animationsOn && "animate-fade-in"
          )}
        >
          <span className="relative flex size-6 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500 to-cyan-400 text-white shadow-inner">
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

  return (
    <div
      className="fixed bottom-4 right-4 z-40 select-none sm:bottom-5 sm:right-5"
      style={{ transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
    >
      {/* UI-only Assistant Preview Popover */}
      {panelOpen && (
        <div
          role="dialog"
          aria-label="AutoBot AI Assistant Preview"
          className={cn(
            "absolute bottom-[88px] w-72 rounded-2xl border border-indigo-400/25 bg-card/95 p-4 shadow-2xl shadow-indigo-500/20 backdrop-blur-xl sm:w-80",
            alignLeft ? "left-0" : "right-0",
            animationsOn && "animate-scale-in"
          )}
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 via-blue-500 to-cyan-400 p-1.5 text-white shadow-md shadow-indigo-500/30">
                <AstroMiniHead />
              </div>
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="text-sm font-semibold tracking-tight">AutoBot</span>
                  <span className="rounded-full bg-primary/15 px-2 py-0.5 text-[10px] font-semibold text-primary">
                    AI Mascot
                  </span>
                </div>
                <p className="text-[11px] text-muted-foreground">Interactive assistant preview</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setPanelOpen(false)}
              aria-label="Close assistant preview"
              className="rounded-lg p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            >
              <X className="size-4" />
            </button>
          </div>

          <p className="mt-3 rounded-xl border border-border/60 bg-muted/40 px-3 py-2.5 text-xs leading-relaxed text-muted-foreground">
            Hi! I&apos;m <strong className="text-foreground">AutoBot</strong>. Drag me anywhere on screen, or
            use the controls below. AI chat &amp; smart guidance are coming soon.
          </p>

          <div className="mt-3 grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={triggerJoy}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-indigo-500/25 bg-indigo-500/10 px-3 py-2 text-xs font-medium text-indigo-600 transition-all hover:bg-indigo-500/20 active:scale-95 dark:text-indigo-300"
            >
              <Sparkles className="size-3.5" />
              Say Hi
            </button>
            <button
              type="button"
              onClick={toggleAnimations}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-border/70 bg-background/70 px-3 py-2 text-xs font-medium text-foreground transition-all hover:bg-accent active:scale-95"
            >
              {animationsOn ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
              {animationsOn ? "Pause Anim" : "Play Anim"}
            </button>
          </div>

          <div className="mt-2 flex items-center justify-between border-t border-border/60 pt-2.5 text-[11px] text-muted-foreground">
            <button
              type="button"
              onClick={() => setOffset({ x: 0, y: 0 })}
              className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 transition-colors hover:bg-accent hover:text-foreground"
            >
              <RotateCcw className="size-3" />
              Reset spot
            </button>
            <button
              type="button"
              onClick={() => toggleMinimized(true)}
              className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 transition-colors hover:bg-accent hover:text-foreground"
            >
              <Minimize2 className="size-3" />
              Minimize
            </button>
          </div>
        </div>
      )}

      {/* Hover label pill */}
      {hovered && !panelOpen && !dragging && (
        <div
          className={cn(
            "pointer-events-none absolute -top-9 right-0 whitespace-nowrap rounded-full border border-indigo-400/30 bg-card/95 px-2.5 py-1 text-[11px] font-medium text-foreground shadow-lg backdrop-blur-md",
            animationsOn && "animate-fade-in"
          )}
        >
          AutoBot · Drag or click
        </div>
      )}

      {/* Main 3D Astro Bot-inspired interactive button */}
      <div className="relative flex flex-col items-center">
        {/* Sparkle burst on click */}
        {sparkles && animationsOn && (
          <div className="pointer-events-none absolute -inset-3 flex items-center justify-center">
            <span className="absolute -top-2 left-1 size-2 animate-ping rounded-full bg-cyan-400" />
            <span className="absolute -top-1 right-0 size-2 animate-ping rounded-full bg-indigo-400 [animation-delay:120ms]" />
            <span className="absolute bottom-3 -left-2 size-1.5 animate-ping rounded-full bg-sky-300 [animation-delay:220ms]" />
          </div>
        )}

        <button
          type="button"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onMouseEnter={() => setHovered(true)}
          onMouseLeave={() => setHovered(false)}
          aria-label="Open AutoBot AI Assistant"
          aria-expanded={panelOpen}
          className={cn(
            "group relative flex size-16 items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 focus-visible:ring-offset-2 sm:size-[72px]",
            dragging ? "cursor-grabbing scale-105" : "cursor-grab",
            animationsOn && !dragging && !isJumping && "animate-mascot-float",
            animationsOn && isJumping && "animate-mascot-jump"
          )}
        >
          {/* Ambient 3D thruster / aura glow */}
          <span
            aria-hidden="true"
            className={cn(
              "pointer-events-none absolute inset-1 rounded-full bg-gradient-to-tr from-indigo-500/35 via-blue-500/25 to-cyan-400/40 blur-md transition-opacity duration-300",
              hovered || panelOpen ? "opacity-100" : "opacity-70"
            )}
          />

          {/* 3D Astro Bot SVG Character */}
          <AstroBotSvg
            happy={isHappy}
            blinking={isBlinking}
            waving={animationsOn && (hovered || isJumping || mood === "happy")}
            animationsOn={animationsOn}
          />

          {/* Subtle drag hint badge on hover */}
          <span
            aria-hidden="true"
            className="pointer-events-none absolute -bottom-0.5 right-0 flex size-5 items-center justify-center rounded-full border border-white/30 bg-indigo-600 text-white opacity-0 shadow-sm transition-opacity duration-200 group-hover:opacity-100"
          >
            <Move className="size-2.5" />
          </span>
        </button>

        {/* Ground shadow beneath floating bot */}
        <span
          aria-hidden="true"
          className={cn(
            "pointer-events-none -mt-1.5 h-2 w-10 rounded-full bg-indigo-950/35 blur-[3px] dark:bg-cyan-400/25",
            animationsOn && !dragging && "animate-mascot-shadow"
          )}
        />
      </div>
    </div>
  );
}

function AstroBotSvg({
  happy,
  blinking,
  waving,
  animationsOn,
}: {
  happy: boolean;
  blinking: boolean;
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
        {/* 3D glossy white helmet gradient */}
        <radialGradient id="astro-shell" cx="35%" cy="28%" r="70%">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="55%" stopColor="#eef2ff" />
          <stop offset="100%" stopColor="#c7d2fe" />
        </radialGradient>
        {/* Dark obsidian visor */}
        <linearGradient id="astro-visor" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#0f172a" />
          <stop offset="100%" stopColor="#020617" />
        </linearGradient>
        {/* Blue/indigo ear & chest accent */}
        <linearGradient id="astro-blue" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#38bdf8" />
          <stop offset="50%" stopColor="#3b82f6" />
          <stop offset="100%" stopColor="#4f46e5" />
        </linearGradient>
        {/* Cyan LED eye glow */}
        <filter id="astro-glow" x="-30%" y="-30%" width="160%" height="160%">
          <feGaussianBlur stdDeviation="1.4" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      {/* Jetpack thruster glow */}
      <ellipse
        cx="40"
        cy="74"
        rx="11"
        ry="4"
        fill="#22d3ee"
        opacity={animationsOn ? "0.55" : "0.3"}
      />

      {/* Antenna stem & glowing orb */}
      <path d="M40 14 L40 8" stroke="#94a3b8" strokeWidth="2.4" strokeLinecap="round" />
      <circle
        cx="40"
        cy="6.5"
        r="3.8"
        fill="url(#astro-blue)"
        filter="url(#astro-glow)"
      />
      <circle cx="38.8" cy="5.4" r="1.1" fill="#e0f2fe" />

      {/* Left & Right Ear Pods */}
      <rect x="10" y="27" width="7" height="16" rx="3.5" fill="url(#astro-blue)" />
      <rect x="63" y="27" width="7" height="16" rx="3.5" fill="url(#astro-blue)" />
      <rect x="11.5" y="30" width="2" height="10" rx="1" fill="#bae6fd" opacity="0.7" />
      <rect x="66.5" y="30" width="2" height="10" rx="1" fill="#bae6fd" opacity="0.7" />

      {/* Body / Torso */}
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
      {/* Chest core */}
      <rect x="33" y="57" width="14" height="9" rx="4.5" fill="#0f172a" />
      <circle cx="40" cy="61.5" r="2.8" fill="#22d3ee" filter="url(#astro-glow)" />

      {/* Left floating hand */}
      <g
        style={{ transformOrigin: "17px 58px" }}
        className={cn(waving && "animate-mascot-wave")}
      >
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

      {/* Right floating hand */}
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

      {/* 3D Helmet Head */}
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

      {/* Top helmet specular highlight */}
      <ellipse cx="32" cy="19" rx="11" ry="3.2" fill="#ffffff" opacity="0.85" />

      {/* Visor */}
      <rect x="20" y="21" width="40" height="27" rx="12" fill="url(#astro-visor)" />
      {/* Subtle visor glass reflection */}
      <path
        d="M25 24.5 Q40 22 55 24.5"
        stroke="#94a3b8"
        strokeWidth="1.2"
        strokeLinecap="round"
        fill="none"
        opacity="0.35"
      />

      {/* Expressive Glowing Cyan Eyes */}
      <g filter="url(#astro-glow)">
        {blinking ? (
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
