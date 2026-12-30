"use client";
import { useState } from "react";
import { ScanSearch, PenLine, Send, MessagesSquare, ShieldCheck, MoveRight } from "lucide-react";
import { Mark } from "./navigation";

const people = [
  [
    "Scout",
    ScanSearch,
    "Finds work that fits",
    "Checks your chosen sources against your skills and search rules.",
    "Three remote design roles ready to review.",
  ],
  [
    "Writer",
    PenLine,
    "Turns a brief into a draft",
    "Uses the listing and your profile to structure a first response.",
    "A tailored proposal waiting for your edits.",
  ],
  [
    "Applier",
    Send,
    "Organizes applications",
    "Keeps your saved opportunities and application stages up to date.",
    "Two drafts waiting for a decision.",
  ],
  [
    "Closer",
    MessagesSquare,
    "Helps with the follow-up",
    "Prepares replies to client questions for your approval.",
    "A draft reply asking about the delivery date.",
  ],
  [
    "Account Keeper",
    ShieldCheck,
    "Monitors your accounts",
    "Checks connection status and your available credits.",
    "A reminder to review a disconnected account.",
  ],
] as const;
export default function AgentShowcase() {
  const [active, set] = useState(0);
  const [name, Icon, title, desc, example] = people[active];
  return (
    <section className="ag-bound ag-section ag-show ag-agents ag-reveal" id="agents">
      <div className="ag-show-text" id="workforce">
        <p className="ag-kicker">AI-powered workforce</p>
        <h2>Meet your AI assistants.</h2>
        <p>Pick an agent to see its role. You set the schedule and decide what reaches a client.</p>
        <div key={name} className="ag-agent-copy" aria-live="polite">
          <h3>
            <Icon size={20} />
            {name}
          </h3>
          <h4>{title}</h4>
          <p>{desc}</p>
          <p className="ag-result">
            <MoveRight size={17} />
            Example · {example}
          </p>
        </div>
      </div>
      <div className="ag-hub" role="group" aria-label="Choose an AI agent">
        <svg viewBox="0 0 500 400" preserveAspectRatio="none" aria-hidden="true" fill="none">
          {[
            [250, 48],
            [416, 159],
            [372, 342],
            [128, 342],
            [84, 159],
          ].map(([x, y], i) => (
            <path
              key={x}
              d={`M250 200 L${x} ${y}`}
              stroke="currentColor"
              className={i === active ? "ag-flow" : ""}
              strokeWidth="2"
            />
          ))}
        </svg>
        <div className="ag-core">
          <Mark />
        </div>
        {people.map(([label, Glyph], i) => (
          <button key={label} aria-pressed={active === i} className={"ag-node ag-node" + i} onClick={() => set(i)}>
            <Glyph size={22} />
            {label}
          </button>
        ))}
      </div>
    </section>
  );
}
