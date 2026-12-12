const TASKS = [
  { text: "Scan 40+ job & gig feeds and score high-fit matches", state: "Working...", dot: "bg-orange-400", opacity: "opacity-100" },
  { text: "Draft tailored proposal & milestone schedule", state: "Done", dot: "bg-emerald-400", opacity: "opacity-85" },
  { text: "Verify order cover & send client invoice pay link", state: "Done", dot: "bg-emerald-400", opacity: "opacity-55" },
];

export function AuthShowcase() {
  return (
    <aside className="relative flex flex-1 flex-col justify-between overflow-hidden rounded-2xl border border-black/[0.06] bg-gradient-to-b from-[#F4F6FB] via-[#E5ECFF] to-[#5677FC] p-9 text-zinc-900 shadow-sm dark:border-white/10 dark:from-zinc-900 dark:via-[#161F3D] dark:to-[#2944B5] dark:text-white xl:p-11">
      {/* Soft luminous radial accent */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_78%_34%,rgba(59,130,246,0.16),transparent_48%)]" />

      {/* Top copy */}
      <div className="relative z-10 max-w-md">
        <h2 className="text-[1.75rem] font-bold leading-[1.15] tracking-[-0.03em] xl:text-[2.05rem]">
          Find, Pitch &amp; Manage Freelance Work at Scale
        </h2>
        <p className="mt-3 text-[13.5px] leading-relaxed text-zinc-600 dark:text-zinc-300">
          Manage every job radar, AI proposal, milestone invoice, and payout from one intelligent workspace built for modern freelancers and agencies.
        </p>
      </div>

      {/* Isometric 3D Frosted Keycap Grid + Raised Blue Autopilot Tile */}
      <div className="pointer-events-none relative -my-8 flex items-center justify-end select-none" aria-hidden="true">
        <svg viewBox="0 0 520 340" className="w-full max-w-[490px] translate-x-6 drop-shadow-[0_18px_36px_rgba(37,99,235,0.12)]" fill="none">
          <defs>
            <linearGradient id="tileTop" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.92" />
              <stop offset="100%" stopColor="#E4ECFF" stopOpacity="0.72" />
            </linearGradient>
            <linearGradient id="tileSideL" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#DDE6FC" stopOpacity="0.85" />
              <stop offset="100%" stopColor="#C4D3FA" stopOpacity="0.55" />
            </linearGradient>
            <linearGradient id="tileSideR" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#CFDDFC" stopOpacity="0.85" />
              <stop offset="100%" stopColor="#B1C5F8" stopOpacity="0.55" />
            </linearGradient>
            <linearGradient id="blueTop" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#3B82F6" />
              <stop offset="100%" stopColor="#2563EB" />
            </linearGradient>
            <linearGradient id="blueSideL" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#1D4ED8" />
              <stop offset="100%" stopColor="#1E40AF" />
            </linearGradient>
            <linearGradient id="blueSideR" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#1E40AF" />
              <stop offset="100%" stopColor="#1E3A8A" />
            </linearGradient>
            <filter id="blueGlow" x="-30%" y="-30%" width="160%" height="180%">
              <feDropShadow dx="0" dy="14" stdDeviation="12" floodColor="#1D4ED8" floodOpacity="0.35" />
            </filter>
          </defs>

          {/* Background frosted isometric tiles */}
          {[
            [180, 175], [248, 136], [316, 97], [384, 58],
            [248, 214], [316, 175], [384, 136], [452, 97],
            [316, 253], [384, 214], [452, 175],
          ].map(([cx, cy], idx) => (
            <g key={idx} transform={`translate(${cx}, ${cy})`}>
              {/* Top face */}
              <path d="M0 -34 L56 -2 Q60 0 56 2 L0 34 L-56 2 Q-60 0 -56 -2 Z" fill="url(#tileTop)" stroke="white" strokeOpacity="0.7" strokeWidth="1" />
              {/* Left bevel */}
              <path d="M-58 1 L0 34 L0 44 L-58 11 Z" fill="url(#tileSideL)" />
              {/* Right bevel */}
              <path d="M58 1 L0 34 L0 44 L58 11 Z" fill="url(#tileSideR)" />
            </g>
          ))}

          {/* Raised Hero Blue Tile */}
          <g transform="translate(384, 108)" filter="url(#blueGlow)">
            {/* Shadow on lower tile */}
            <ellipse cx="0" cy="40" rx="48" ry="22" fill="#1D4ED8" opacity="0.22" />
            {/* Left bevel */}
            <path d="M-58 2 L0 35 L0 52 L-58 19 Z" fill="url(#blueSideL)" />
            {/* Right bevel */}
            <path d="M58 2 L0 35 L0 52 L58 19 Z" fill="url(#blueSideR)" />
            {/* Top face */}
            <path d="M0 -35 L56 -2 Q60 0 56 2 L0 35 L-56 2 Q-60 0 -56 -2 Z" fill="url(#blueTop)" stroke="#93C5FD" strokeOpacity="0.65" strokeWidth="1.2" />
            {/* Center white emblem */}
            <g transform="translate(0, 0) scale(1, 0.58) rotate(45)">
              <circle cx="0" cy="0" r="22" fill="white" />
              <path d="M0 -13 L4.2 -4.2 L13 0 L4.2 4.2 L0 13 L-4.2 4.2 L-13 0 L-4.2 -4.2 Z" fill="#2563EB" />
            </g>
          </g>
        </svg>
      </div>

      {/* Bottom frosted task stack */}
      <div className="relative z-10 space-y-2.5">
        {TASKS.map((t) => (
          <div
            key={t.text}
            className={`flex items-center justify-between gap-4 rounded-xl border border-white/25 bg-white/15 px-4 py-3 text-white backdrop-blur-md shadow-[0_4px_18px_rgba(30,58,138,0.12)] ${t.opacity}`}
          >
            <div className="flex min-w-0 items-center gap-3">
              <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-white/20">
                <span className="size-2 rounded-full bg-white shadow-[0_0_8px_rgba(255,255,255,0.9)]" />
              </span>
              <span className="truncate text-xs font-medium text-white/95 sm:text-[13px]">{t.text}</span>
            </div>
            <span className="flex shrink-0 items-center gap-1.5 text-[11px] font-medium text-white/90">
              {t.state}
              <span className={`size-2 rounded-full ${t.dot}`} />
            </span>
          </div>
        ))}
      </div>
    </aside>
  );
}
