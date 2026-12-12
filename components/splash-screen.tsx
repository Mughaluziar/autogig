"use client";
import * as React from "react";

// Shows once per browser session on first load. Dismissed automatically after
// the app mounts or after MAX_MS, whichever comes first.
const MAX_MS = 2800;
const SESSION_KEY = "ag-splash-seen";

export function SplashScreen({ children }: { children: React.ReactNode }) {
  const [visible, setVisible] = React.useState(false);
  const [leaving, setLeaving] = React.useState(false);

  React.useEffect(() => {
    // Only show once per session
    if (typeof sessionStorage !== "undefined" && sessionStorage.getItem(SESSION_KEY)) return;
    setVisible(true);

    const dismiss = () => {
      setLeaving(true);
      setTimeout(() => setVisible(false), 600);
      sessionStorage.setItem(SESSION_KEY, "1");
    };

    const t = setTimeout(dismiss, MAX_MS);
    return () => clearTimeout(t);
  }, []);

  return (
    <>
      {children}
      {visible && <Splash leaving={leaving} />}
    </>
  );
}

function Splash({ leaving }: { leaving: boolean }) {
  const [progress, setProgress] = React.useState(0);

  React.useEffect(() => {
    // Animate progress bar: fast start, ease into 95%, final jump on leave
    const steps = [
      { target: 40, delay: 0, duration: 400 },
      { target: 70, delay: 400, duration: 500 },
      { target: 88, delay: 900, duration: 700 },
      { target: 95, delay: 1600, duration: 800 },
    ];
    const timers = steps.map(({ target, delay }) =>
      setTimeout(() => setProgress(target), delay)
    );
    return () => timers.forEach(clearTimeout);
  }, []);

  React.useEffect(() => {
    if (leaving) setProgress(100);
  }, [leaving]);

  const ORBS = [
    { size: 320, x: "10%", y: "15%", color: "hsl(262,83%,65%)", delay: "0s", dur: "6s" },
    { size: 260, x: "75%", y: "10%", color: "hsl(199,89%,60%)", delay: "1s", dur: "7s" },
    { size: 200, x: "60%", y: "65%", color: "hsl(316,72%,60%)", delay: "0.5s", dur: "5s" },
    { size: 180, x: "5%",  y: "60%", color: "hsl(142,76%,56%)", delay: "1.5s", dur: "8s" },
    { size: 140, x: "45%", y: "80%", color: "hsl(36,95%,60%)",  delay: "0.8s", dur: "6.5s" },
  ];

  const PARTICLES = Array.from({ length: 24 }, (_, i) => ({
    id: i,
    x: Math.random() * 100,
    y: Math.random() * 100,
    size: 2 + Math.random() * 4,
    delay: Math.random() * 2,
    dur: 2 + Math.random() * 3,
    color: ["#a78bfa", "#38bdf8", "#f472b6", "#34d399", "#fb923c", "#818cf8"][i % 6],
  }));

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 9999,
        background: "#07070f",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        transition: leaving ? "opacity 0.6s ease, transform 0.6s ease" : undefined,
        opacity: leaving ? 0 : 1,
        transform: leaving ? "scale(1.04)" : "scale(1)",
        overflow: "hidden",
      }}
    >
      {/* Animated background orbs */}
      {ORBS.map((o, i) => (
        <div
          key={i}
          style={{
            position: "absolute",
            left: o.x,
            top: o.y,
            width: o.size,
            height: o.size,
            borderRadius: "50%",
            background: o.color,
            filter: "blur(80px)",
            opacity: 0.35,
            animation: `ag-float ${o.dur} ease-in-out ${o.delay} infinite`,
          }}
        />
      ))}

      {/* Rotating ring */}
      <div
        style={{
          position: "absolute",
          width: 320,
          height: 320,
          borderRadius: "50%",
          border: "1px solid rgba(167,139,250,0.2)",
          animation: "ag-spin 8s linear infinite",
        }}
      />
      <div
        style={{
          position: "absolute",
          width: 220,
          height: 220,
          borderRadius: "50%",
          border: "1px solid rgba(56,189,248,0.15)",
          animation: "ag-spin-rev 6s linear infinite",
        }}
      />

      {/* Floating particles */}
      {PARTICLES.map((p) => (
        <div
          key={p.id}
          style={{
            position: "absolute",
            left: `${p.x}%`,
            top: `${p.y}%`,
            width: p.size,
            height: p.size,
            borderRadius: "50%",
            background: p.color,
            opacity: 0.7,
            animation: `ag-twinkle ${p.dur}s ease-in-out ${p.delay}s infinite`,
          }}
        />
      ))}

      {/* Center logo */}
      <div style={{ position: "relative", zIndex: 2, textAlign: "center" }}>
        {/* Logo icon */}
        <div
          style={{
            margin: "0 auto 20px",
            width: 80,
            height: 80,
            borderRadius: 24,
            background: "linear-gradient(135deg, #8b5cf6 0%, #06b6d4 50%, #ec4899 100%)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            boxShadow: "0 0 60px rgba(139,92,246,0.6), 0 0 120px rgba(6,182,212,0.3)",
            animation: "ag-pulse-logo 2s ease-in-out infinite",
          }}
        >
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none">
            <path d="M12 2L2 7l10 5 10-5-10-5z" fill="white" opacity="0.9" />
            <path d="M2 17l10 5 10-5" stroke="white" strokeWidth="1.5" strokeLinecap="round" fill="none" opacity="0.7" />
            <path d="M2 12l10 5 10-5" stroke="white" strokeWidth="1.5" strokeLinecap="round" fill="none" opacity="0.5" />
          </svg>
        </div>

        {/* Brand name */}
        <div
          style={{
            fontSize: 42,
            fontWeight: 800,
            letterSpacing: "-1.5px",
            background: "linear-gradient(90deg, #a78bfa, #38bdf8, #f472b6, #34d399)",
            backgroundSize: "300% 100%",
            WebkitBackgroundClip: "text",
            WebkitTextFillColor: "transparent",
            backgroundClip: "text",
            animation: "ag-gradient-shift 3s linear infinite",
            fontFamily: "system-ui, -apple-system, sans-serif",
            lineHeight: 1,
          }}
        >
          AutoGig
        </div>

        {/* Tagline */}
        <p
          style={{
            marginTop: 10,
            fontSize: 14,
            color: "rgba(255,255,255,0.45)",
            letterSpacing: "0.12em",
            textTransform: "uppercase",
            fontFamily: "system-ui, sans-serif",
            animation: "ag-fade-up 0.6s ease-out 0.3s both",
          }}
        >
          Every platform. Every payment. One Autopilot.
        </p>

        {/* Loading bar */}
        <div
          style={{
            marginTop: 36,
            width: 240,
            height: 3,
            borderRadius: 99,
            background: "rgba(255,255,255,0.08)",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              height: "100%",
              width: `${progress}%`,
              borderRadius: 99,
              background: "linear-gradient(90deg, #8b5cf6, #06b6d4, #ec4899)",
              backgroundSize: "200% 100%",
              transition: "width 0.5s cubic-bezier(0.4,0,0.2,1)",
              animation: "ag-gradient-shift 1.5s linear infinite",
              boxShadow: "0 0 12px rgba(139,92,246,0.8)",
            }}
          />
        </div>

        {/* Loading dots */}
        <div style={{ marginTop: 20, display: "flex", gap: 6, justifyContent: "center" }}>
          {[0, 1, 2].map((i) => (
            <div
              key={i}
              style={{
                width: 6,
                height: 6,
                borderRadius: "50%",
                background: ["#a78bfa", "#38bdf8", "#f472b6"][i],
                animation: `ag-bounce 1.2s ease-in-out ${i * 0.2}s infinite`,
              }}
            />
          ))}
        </div>
      </div>

      {/* Keyframe styles injected inline */}
      <style>{`
        @keyframes ag-float {
          0%, 100% { transform: translateY(0) scale(1); }
          50% { transform: translateY(-24px) scale(1.06); }
        }
        @keyframes ag-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        @keyframes ag-spin-rev {
          from { transform: rotate(0deg); }
          to { transform: rotate(-360deg); }
        }
        @keyframes ag-twinkle {
          0%, 100% { opacity: 0.2; transform: scale(0.8); }
          50% { opacity: 0.9; transform: scale(1.4); }
        }
        @keyframes ag-pulse-logo {
          0%, 100% { box-shadow: 0 0 60px rgba(139,92,246,0.6), 0 0 120px rgba(6,182,212,0.3); transform: scale(1); }
          50% { box-shadow: 0 0 80px rgba(139,92,246,0.9), 0 0 160px rgba(6,182,212,0.5); transform: scale(1.04); }
        }
        @keyframes ag-gradient-shift {
          0% { background-position: 0% 50%; }
          50% { background-position: 100% 50%; }
          100% { background-position: 0% 50%; }
        }
        @keyframes ag-fade-up {
          from { opacity: 0; transform: translateY(10px); }
          to { opacity: 1; transform: translateY(0); }
        }
        @keyframes ag-bounce {
          0%, 80%, 100% { transform: scale(0.6); opacity: 0.4; }
          40% { transform: scale(1.2); opacity: 1; }
        }
      `}</style>
    </div>
  );
}
