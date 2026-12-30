"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  Copy,
  Radar,
  RotateCcw,
  Search,
  Sparkles,
} from "lucide-react";
import { SIGNUP_SKILL_KEY } from "@/lib/landing";

const examples: Record<string, string[]> = {
  React: [
    "React engineer",
    "React dashboard",
    "React checkout",
    "build a working component with sample data",
    "TypeScript",
    "GraphQL",
  ],
  "Web Development": [
    "Web developer",
    "Portfolio website",
    "Booking page",
    "prototype the main page on mobile first",
    "HTML",
    "SEO",
  ],
  "UI/UX Design": [
    "Product designer",
    "Mobile checkout",
    "Design system",
    "map the main user journey and share a clickable prototype",
    "Figma",
    "Illustration",
  ],
  WordPress: [
    "WordPress developer",
    "Magazine website",
    "Blog migration",
    "test one template on a staging site",
    "PHP",
    "Analytics",
  ],
  Shopify: [
    "Shopify developer",
    "Shopify store refresh",
    "Shopify product page",
    "review the product page and test a revised layout on a duplicate theme",
    "Liquid",
    "Photography",
  ],
  Python: [
    "Python engineer",
    "Python reporting tool",
    "CSV automation",
    "check a sample of the input data and write a small test",
    "SQL",
    "Docker",
  ],
  "Digital Marketing": [
    "Growth marketer",
    "Email campaign",
    "Search campaign",
    "identify the audience and propose two messages to test",
    "Analytics",
    "Video",
  ],
  "Video Editing": [
    "Video editor",
    "Product launch video",
    "Social clips",
    "cut a short opening sequence for feedback",
    "Premiere",
    "3D animation",
  ],
  Copywriting: [
    "Content writer",
    "Landing page copy",
    "Email series",
    "outline the customer problem and share two headline options",
    "Editing",
    "SEO",
  ],
  "Logo design": [
    "Brand designer",
    "Studio identity",
    "Logo refresh",
    "sketch two directions and test them at small sizes",
    "Illustrator",
    "Motion",
  ],
};
const stages = ["Skills", "Scan", "Matches", "Proposal"];
const prices = ["Remote · Full-time", "$2,500 fixed", "$45 / hour"];
type Preset = { skill: string; index: number };
function proposal(title: string, action: string, tone: string, version: number, isJob: boolean) {
  const subject = isJob ? "the " + title + " role" : "“" + title + "”";
  const intro =
    tone === "Friendly"
      ? "Hi there! I’d love to hear more about " + subject + "."
      : tone === "Concise"
        ? "My approach to " + subject + " would be simple."
        : "Thank you for sharing the details of " + subject + ".";
  const question =
    version % 2
      ? "Which constraint should guide the first version?"
      : "What would make the first version a success for you?";
  const followUp = tone === "Concise" ? "" : " After your review, I’d refine the result and document the handoff.";
  return intro + "\n\nFirst, I’d " + action + "." + followUp + "\n\n" + question;
}
export function Demo({ initial }: { initial: Preset | null }) {
  const [skill, setSkill] = useState(initial?.skill ?? "React");
  const [step, setStep] = useState(initial ? 3 : 0);
  const [index, setIndex] = useState(initial?.index ?? 1);
  const [typed, setTyped] = useState("");
  const [tone, setTone] = useState("Professional");
  const [draft, setDraft] = useState("");
  const [version, setVersion] = useState(0);
  const [feedback, setFeedback] = useState("");
  const [edited, setEdited] = useState(false);
  const sample = Object.hasOwn(examples, skill)
    ? examples[skill]
    : [
        skill + " specialist",
        skill + " launch project",
        skill + " support",
        "review the brief and agree on a small first deliverable",
        "Communication",
        "Project management",
      ];
  const [job, gig, project, action, tool, gap] = sample;
  const title = sample[index];
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );
  useEffect(() => {
    if (step !== 3 || edited) return;
    const text = proposal(title, action, tone, version, index === 0);
    const instant = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let cursor = instant ? text.length : 10;
    setDraft(text.slice(0, cursor));
    if (instant) return;
    const id = window.setInterval(() => {
      cursor += 12;
      setDraft(text.slice(0, cursor));
      if (cursor >= text.length) clearInterval(id);
    }, 20);
    return () => clearInterval(id);
  }, [step, title, action, tone, version, edited, index]);
  function scan(next: string) {
    if (!next.trim()) return;
    setSkill(next.trim());
    setStep(1);
    setFeedback("");
    setTyped("");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setStep(2), 600);
  }
  function replace() {
    return !edited || window.confirm("Replace your edited example proposal?");
  }
  function back() {
    if (!replace()) return;
    setEdited(false);
    setStep(2);
    setFeedback("");
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(draft);
      setFeedback("Copied to clipboard");
    } catch {
      area.current?.focus();
      area.current?.select();
      setFeedback("Text selected. Use your device’s Copy action.");
    }
  }
  return (
    <section className="ag-bound ag-section ag-demo ag-reveal" id="how-it-works">
      <div className="ag-center">
        <p className="ag-kicker">How it works</p>
        <h2>From a skill to a proposal.</h2>
        <p>Try a sample search before you sign up. Nothing is sent.</p>
      </div>
      <div className="ag-demo-box" id="demo">
        <ol className="ag-progress">
          {stages.map((s, i) => (
            <li aria-current={step === i ? "step" : undefined} key={s} data-done={step > i}>
              <span>{i < step ? <Check size={15} /> : i + 1}</span>
              {s}
            </li>
          ))}
        </ol>
        <div className="ag-stage">
          {step === 0 && (
            <>
              <h3>What do you do best?</h3>
              <div className="ag-chips">
                {Object.keys(examples).map((s) => (
                  <button key={s} onClick={() => scan(s)}>
                    {s}
                  </button>
                ))}
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  scan(typed || skill);
                }}
              >
                <Search size={18} />
                <input
                  aria-label="Enter a skill"
                  value={typed}
                  maxLength={32}
                  onChange={(e) => setTyped(e.target.value)}
                  placeholder="Enter a skill"
                />
                <button className="ag-btn ag-primary" disabled={!!typed && !typed.trim()}>
                  Scan <ArrowRight size={15} />
                </button>
              </form>
            </>
          )}
          {step === 1 && (
            <div className="ag-scanning" role="status">
              <Radar size={54} />
              Finding sample matches for {skill}…
            </div>
          )}
          {step === 2 && (
            <>
              <h3 aria-live="polite">3 sample matches for {skill}</h3>
              {[job, gig, project].map((t, i) => (
                <button
                  key={t}
                  className="ag-match"
                  onClick={() => {
                    setIndex(i);
                    setStep(3);
                    setEdited(false);
                    setFeedback("");
                  }}
                >
                  <span className="ag-percent">{[96, 92, 84][i]}%</span>
                  <span>
                    <strong>{t}</strong>
                    <small>
                      {i ? "Gig" : "Job"} · {prices[i]}
                    </small>
                  </span>
                  <ChevronRight size={19} />
                </button>
              ))}
            </>
          )}
          {step === 3 && (
            <div className="ag-editor">
              <div>
                <button className="ag-link" onClick={back}>
                  <ArrowLeft size={16} /> Back to matches
                </button>
                <h3>{title}</h3>
                <small>{prices[index]} · Sample brief</small>
                <p>We need someone to {action}. Please explain your first step.</p>
                <p>
                  <strong>Relevant skills</strong>
                  <br />
                  {skill} · {tool}
                </p>
                <p>Skill to confirm · {gap}</p>
              </div>
              <div>
                <label>
                  Tone{" "}
                  <select
                    value={tone}
                    onChange={(e) => {
                      if (replace()) {
                        setTone(e.target.value);
                        setEdited(false);
                        setFeedback("");
                      }
                    }}
                  >
                    {["Professional", "Friendly", "Concise"].map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </select>
                </label>
                <textarea
                  data-edited={edited}
                  ref={area}
                  aria-label="Example proposal"
                  rows={7}
                  value={draft}
                  onChange={(e) => {
                    setEdited(true);
                    setDraft(e.target.value);
                    setFeedback("");
                  }}
                />
                <small>
                  {draft.trim().split(/\s+/).filter(Boolean).length} words ·{" "}
                  {draft.trim().endsWith("?") ? "Ends with a question" : "Try ending with a question"}
                </small>
                <div className="ag-actions">
                  <button
                    className="ag-btn"
                    onClick={() => {
                      if (replace()) {
                        setEdited(false);
                        setVersion((v) => v + 1);
                        setFeedback("");
                      }
                    }}
                  >
                    <Sparkles size={16} />
                    Regenerate
                  </button>
                  <button className="ag-btn ag-primary" disabled={!draft.trim()} onClick={copy}>
                    <Copy size={16} />
                    Copy
                  </button>
                </div>
                <small role="status">{feedback}</small>
              </div>
            </div>
          )}
        </div>
        <div className="ag-demo-foot">
          {step === 0 ? (
            <small>Example listings only</small>
          ) : (
            <button
              className="ag-link"
              onClick={() => {
                if (!replace()) return;
                if (timer.current) clearTimeout(timer.current);
                setStep(0);
                setEdited(false);
                setFeedback("");
                setSkill("React");
                setTone("Professional");
              }}
            >
              <RotateCcw size={15} />
              Restart demo
            </button>
          )}
          <Link
            className="ag-link"
            href="/signup"
            onClick={() => {
              try {
                sessionStorage.setItem(SIGNUP_SKILL_KEY, typed.trim() || skill);
              } catch {
                /* Storage may be disabled. */
              }
            }}
          >
            Start free <ArrowRight size={16} />
          </Link>
        </div>
      </div>
    </section>
  );
}
