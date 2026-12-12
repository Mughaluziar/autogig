import { NextResponse } from "next/server";

type IncomingMessage = {
  role: "user" | "assistant";
  content: string;
};

const SYSTEM_PROMPT = `You are AutoBot, the friendly, helpful 3D robotic AI assistant for AutoGig (Autopilot) — an AI-powered freelance agency, job-hunting, and financial protection ecosystem.

Your role:
- Help freelancers, agency admins, and investors navigate AutoGig clearly and concisely.
- Give practical, step-by-step guidance tailored to the page the user is currently viewing.
- Key AutoGig modules:
  • Command Center (/dashboard/command): Agency KPIs, AI agent fleet, HITL approvals, notifications.
  • Job Radar & Gigs (/dashboard/job-radar, /dashboard/gigs): Multi-platform job feeds, match scoring, AI proposal drafts (human-approved).
  • Agent Fleet & Automation (/dashboard/agents, /dashboard/automation): Automated workflows and guardrails.
  • Freelancer Portal (/freelancer): Open specs, bidding, active contracts, earnings.
  • Money, Banking & Protection (/dashboard/money, /dashboard/banking, /dashboard/capital): Invoices, payouts, and order protection.
  • Investor Portal (/investor): Marketplace listings and portfolio tracking.
- Never invent user account data, live balances, or claim an external action was executed.
- Keep responses concise (2-5 sentences or short bullet points) and friendly.`;

export async function POST(req: Request) {
  const apiKey = process.env.GEMINI_API_KEY?.trim();
  if (!apiKey) {
    return NextResponse.json(
      {
        error:
          "GEMINI_API_KEY is not configured. Add GEMINI_API_KEY to .env.local and restart the server.",
      },
      { status: 503 }
    );
  }

  let body: { messages?: unknown; pathname?: unknown };
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }

  if (!Array.isArray(body.messages) || body.messages.length === 0) {
    return NextResponse.json({ error: "messages array is required." }, { status: 400 });
  }

  const sanitized: IncomingMessage[] = body.messages
    .slice(-12)
    .filter(
      (m): m is IncomingMessage =>
        Boolean(m) &&
        typeof m === "object" &&
        ((m as IncomingMessage).role === "user" || (m as IncomingMessage).role === "assistant") &&
        typeof (m as IncomingMessage).content === "string" &&
        (m as IncomingMessage).content.trim().length > 0
    )
    .map((m) => ({
      role: m.role,
      content: m.content.trim().slice(0, 2000),
    }));

  if (sanitized.length === 0) {
    return NextResponse.json({ error: "At least one non-empty message is required." }, { status: 400 });
  }

  const pathname = typeof body.pathname === "string" ? body.pathname.slice(0, 200) : "/";
  const model = process.env.GEMINI_MODEL?.trim() || "gemini-2.5-flash";

  const geminiBody = {
    systemInstruction: {
      parts: [
        {
          text: `${SYSTEM_PROMPT}\n\nCurrent page path: ${pathname}`,
        },
      ],
    },
    contents: sanitized.map((m) => ({
      role: m.role === "assistant" ? "model" : "user",
      parts: [{ text: m.content }],
    })),
    generationConfig: {
      temperature: 0.7,
      maxOutputTokens: 600,
    },
  };

  try {
    const endpoint = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent?key=${encodeURIComponent(apiKey)}`;
    const upstream = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(geminiBody),
    });

    const data = await upstream.json().catch(() => null);

    if (!upstream.ok) {
      const msg =
        data?.error?.message ||
        (upstream.status === 429
          ? "Gemini rate limit reached. Please wait a moment and try again."
          : "Gemini API request failed.");
      return NextResponse.json({ error: msg }, { status: upstream.status >= 400 && upstream.status < 600 ? upstream.status : 502 });
    }

    const reply =
      data?.candidates?.[0]?.content?.parts
        ?.map((p: { text?: string }) => p?.text ?? "")
        .join("")
        .trim() ?? "";

    if (!reply) {
      return NextResponse.json(
        { error: "Gemini returned an empty response. Please try rephrasing." },
        { status: 502 }
      );
    }

    return NextResponse.json({ reply });
  } catch {
    return NextResponse.json(
      { error: "Could not reach Gemini API. Check your network connection." },
      { status: 502 }
    );
  }
}
