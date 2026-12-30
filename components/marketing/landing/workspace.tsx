"use client";
import { useState } from "react";
import {
  ArrowRight,
  Bookmark,
  Check,
  CircleDashed,
  PanelsTopLeft,
  BriefcaseBusiness,
  Radar,
  FileText,
  Wallet,
  FolderKanban,
} from "lucide-react";
import Link from "next/link";

const views = [
  [
    "Job Radar",
    Radar,
    "Find roles that fit your skills.",
    "Choose your job boards and filter by location, pay or experience. Check the original listing before applying.",
    "Start scanning",
    "Product designer",
    "Studio North · Remote · Full-time",
    "Figma",
    "Prototyping",
    "Illustration",
    96,
  ],
  [
    "Gig Radar",
    BriefcaseBusiness,
    "Compare briefs and budgets.",
    "See the skills a project calls for, where you match and what to ask the client. Save the best opportunities for later.",
    "Explore freelance opportunities",
    "React dashboard",
    "$2,500 fixed · 3-week delivery",
    "React",
    "TypeScript",
    "GraphQL",
    92,
  ],
  [
    "Proposals",
    FileText,
    "Pick up where you left off.",
    "Use the listing and your profile as a starting point. Edit your proposal and check the details before submitting it.",
    "Try the editor",
    "React dashboard",
    "Draft ready for review",
  ],
  [
    "Contracts",
    FolderKanban,
    "Keep the next milestone in sight.",
    "Follow awarded contracts and review deadlines, outstanding deliveries and milestone decisions.",
    "Explore contracts",
    "Dashboard redesign",
    "2 milestones · $2,500 total",
  ],
  [
    "Earnings",
    Wallet,
    "See what you’ve earned.",
    "Review approved milestones, recorded earnings and payment history alongside your contracts.",
    "Explore earnings",
    "Monthly earnings",
    "Example amounts in USD",
  ],
] as const;
export default function Workspace({
  selected,
  select,
  onDraft,
}: {
  selected: number;
  select: (n: number) => void;
  onDraft: (skill: string, index: number) => void;
}) {
  const [saved, setSaved] = useState<number[]>([]);
  const [name, Icon, headline, body, cta, title, meta, a, b, gap, score] = views[selected];
  const marked = saved.includes(selected);
  return (
    <section className="ag-section ag-alt ag-reveal" id="features">
      <div className="ag-bound ag-show" id="radar">
        <div className="ag-show-text">
          <p className="ag-kicker">Your workspace</p>
          <h2>One place for every opportunity.</h2>
          <div className="ag-tabs" role="group" aria-label="Workspace previews">
            {views.map(([label, Glyph], i) => (
              <button key={label} aria-pressed={selected === i} onClick={() => select(i)}>
                <Glyph size={17} />
                {label}
              </button>
            ))}
          </div>
          <h3>{headline}</h3>
          <p>{body}</p>
          {selected === 2 ? (
            <button className="ag-link" onClick={() => onDraft("React", 1)}>
              {cta} <ArrowRight size={17} />
            </button>
          ) : (
            <Link className="ag-link" href="/signup">
              {cta} <ArrowRight size={17} />
            </Link>
          )}
        </div>
        <div className="ag-screen">
          <div className="ag-window">
            <div className="ag-bar">
              <PanelsTopLeft size={16} /> Mission Control <small>Example</small>
            </div>
            <div className="ag-panel" key={name} aria-live="polite">
              <h3>
                <Icon size={19} />
                {name}
              </h3>
              <div className="ag-pane">
                <h4>{title}</h4>
                <p>{meta}</p>
                {score ? (
                  <>
                    <div className="ag-rank">
                      <div
                        className="ag-gauge"
                        style={{
                          background:
                            "conic-gradient(" + (selected ? "#db65ef" : "#5edbf4") + " " + score + "%, #34314a 0)",
                        }}
                      >
                        <strong>{score}%</strong>
                      </div>
                      <div>
                        <p>Skill match</p>
                        <span>
                          <Check />
                          {a}
                        </span>
                        <span>
                          <Check />
                          {b}
                        </span>
                        <span>
                          <CircleDashed />
                          {gap} · gap
                        </span>
                      </div>
                    </div>
                    <div className="ag-actions">
                      <button
                        className="ag-btn"
                        aria-pressed={marked}
                        onClick={() =>
                          setSaved(marked ? saved.filter((i) => i !== selected) : [...saved, selected])
                        }
                      >
                        <Bookmark size={16} fill={marked ? "currentColor" : "none"} />
                        {marked ? "Saved" : "Save"}
                      </button>
                      <button
                        className="ag-btn ag-primary"
                        onClick={() => onDraft(selected ? "React" : "UI/UX Design", selected)}
                      >
                        Preview draft <ArrowRight size={16} />
                      </button>
                    </div>
                  </>
                ) : selected === 2 ? (
                  <>
                    <p className="ag-excerpt">
                      I would build the first dashboard view with sample data so we can check the layout together.
                      Which metrics should go at the top?
                    </p>
                    <button className="ag-btn ag-primary" onClick={() => onDraft("React", 1)}>
                      Edit an example <ArrowRight size={16} />
                    </button>
                  </>
                ) : selected === 3 ? (
                  <>
                    <p className="ag-excerpt">
                      Wireframes · Approved
                      <br />
                      $1,000
                    </p>
                    <p className="ag-excerpt">
                      Interactive prototype · In review
                      <br />
                      $1,500
                    </p>
                  </>
                ) : (
                  <>
                    <p className="ag-excerpt">Approved this month · $1,000</p>
                    <div
                      className="ag-chart"
                      role="img"
                      aria-label="Example monthly earnings, January to April, 400, 700, 500 and 1000 dollars"
                    >
                      {["Jan", "Feb", "Mar", "Apr"].map((m, i) => (
                        <div key={m}>
                          <i style={{ height: [40, 70, 50, 100][i] }} />
                          {m}
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
