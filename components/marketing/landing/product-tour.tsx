"use client";
import { useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import {
  ArrowRight,
  ArrowUpRight,
  BriefcaseBusiness,
  Check,
  Code2,
  Feather,
  Layers,
  Palette,
  Play,
  Radar,
  Sparkles,
  WandSparkles,
} from "lucide-react";
import { Mark } from "./navigation";
import { Demo } from "./walkthrough";

const AgentShowcase = dynamic(() => import("./agent-showcase"));
const Workspace = dynamic(() => import("./workspace"));

const signals = [
  {
    icon: Palette,
    title: "Product designer",
    sub: "Remote · Full-time",
    score: 96,
    skill: "UI/UX Design",
    index: 0,
  },
  { icon: Code2, title: "React dashboard", sub: "$2,500 · Fixed price", score: 92, skill: "React", index: 1 },
];

function Scope({ onPick }: { onPick: (skill: string, index: number) => void }) {
  return (
    <figure className="ag-scope" aria-label="Example radar matches. Select a listing to preview its proposal.">
      <div className="ag-orbit" aria-hidden="true">
        <div className="ag-sweep" />
        <svg className="ag-rings" viewBox="0 0 500 500" fill="none">
          <g stroke="currentColor" strokeWidth="1">
            {[63, 108, 153, 198, 243].map((r, i) => (
              <circle key={r} cx="250" cy="250" r={r} opacity={i === 4 ? 0.35 : 0.65} />
            ))}
            <circle cx="250" cy="250" r="232" strokeDasharray="1 7.1" strokeWidth="5" />
            <path d="M250 7V493M7 250H493M78 78L422 422M78 422L422 78" strokeDasharray="3 6" />
          </g>
          {[0, 30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330].map((n) => (
            <path
              d="M250 2v10"
              stroke="currentColor"
              strokeWidth="2"
              transform={"rotate(" + n + " 250 250)"}
              key={n}
            />
          ))}
          <path
            d="M250 250L390 110M250 250L110 390"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeDasharray="4 6"
          />
        </svg>
        <div className="ag-core">
          <Mark />
        </div>
        {[
          [21, 31],
          [38, 14],
          [15, 54],
          [70, 45],
          [77, 72],
          [50, 89],
          [62, 22],
          [35, 62],
        ].map(([x, y], i) => (
          <i key={x} style={{ left: x + "%", top: y + "%", animationDelay: i * -0.5 + "s" }} />
        ))}
      </div>
      {signals.map(({ icon: Icon, title, sub, score, skill, index }) => (
        <button key={title} className={"ag-float ag-float" + index} onClick={() => onPick(skill, index)}>
          <span className="ag-job-icon">
            <Icon strokeWidth={2} />
          </span>
          <span>
            <strong>{title}</strong>
            <small>{sub}</small>
          </span>
          <span className="ag-score">{score}% match</span>
          <ArrowUpRight className="ag-open" size={16} />
        </button>
      ))}
      <button className="ag-draft-tag" aria-label="Draft ready" onClick={() => onPick("React", 1)}>
        <WandSparkles size={16} /> Draft ready <ArrowRight size={14} />
      </button>
      <figcaption>
        <span /> Interactive example
      </figcaption>
    </figure>
  );
}

export function ProductTour() {
  const [preset, setPreset] = useState<{ skill: string; index: number; id: number } | null>(null);
  const [selected, select] = useState(0);
  function pick(skill: string, index: number) {
    if (
      document.querySelector("#how-it-works textarea[data-edited=true]") &&
      !window.confirm("Replace your edited example proposal?")
    )
      return;
    setPreset({ skill, index, id: (preset?.id ?? 0) + 1 });
    document.getElementById("how-it-works")?.scrollIntoView({ block: "start" });
  }
  return (
    <>
      <section className="ag-hero">
        <svg className="ag-wave" viewBox="0 0 1500 350" preserveAspectRatio="none" fill="none" aria-hidden="true">
          {Array.from({ length: 23 }, (_, i) => (
            <path
              key={i}
              d={`M-10 ${100 + i * 9} C350 ${420 - i * 6} 635 ${180 + i * 7} 920 ${218 - i * 3} S1290 ${130 + i * 10} 1520 ${5 + i * 5}`}
              stroke="currentColor"
              strokeWidth=".85"
            />
          ))}
        </svg>
        <div className="ag-bound ag-hero-grid">
          <div className="ag-intro">
            <p className="ag-pill">
              <Sparkles size={15} /> AI workspace for freelancers
            </p>
            <h1>
              Find better work.
              <br />
              <span>Pitch with AI.</span>
            </h1>
            <p className="ag-lead">
              Discover jobs and gigs that match your skills. Draft a tailored proposal and track every application
              in one place.
            </p>
            <div className="ag-actions">
              <Link href="/signup" className="ag-btn ag-primary">
                Get started free <ArrowRight size={19} />
              </Link>
              <a href="#how-it-works" className="ag-btn">
                <Play size={15} fill="currentColor" /> See how it works
              </a>
            </div>
            <p className="ag-fine">
              <Check size={16} /> Free Basic plan <span /> <Check size={16} /> You approve every pitch
            </p>
          </div>
          <Scope onPick={pick} />
        </div>
      </section>
      <nav className="ag-rail" aria-label="Features">
        <div className="ag-bound">
          {(
            [
              [Radar, "Job Radar", "#features"],
              [BriefcaseBusiness, "Gig Radar", "#features"],
              [Feather, "AI proposals", "#how-it-works"],
              [Layers, "Agent Fleet", "#agents"],
            ] as const
          ).map(([Icon, name, href], i) => (
            <a
              key={name}
              href={href}
              onClick={() => {
                if (i < 2) select(i);
              }}
            >
              <Icon size={22} />
              {name}
            </a>
          ))}
        </div>
      </nav>
      <Demo key={preset?.id ?? 0} initial={preset} />
      <Workspace selected={selected} select={select} onDraft={pick} />
      <AgentShowcase />
    </>
  );
}
