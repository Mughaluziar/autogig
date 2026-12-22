"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowLeft, ArrowUpRight, MessagesSquare, Send, X } from "lucide-react";
import { API_URL, apiFetch } from "@/lib/api";
import { MAX_MESSAGE, MESSAGES_CHANGED, useConversation, usePolling } from "@/lib/messages";
import { useFloatingDockHidden } from "@/lib/floating-dock";
import { cn, formatRelative } from "@/lib/utils";

/**
 * Floating Messages button and panel, bottom-left so it never competes with AutoBot (bottom-right). Desktop only:
 * below `lg` the shell's top bar has a Messages button instead, so nothing floats over the page on a phone. Lists come from
 * GET /api/messages/summary (backend/app/routers/messages.py); a direct conversation is read and answered in place with
 * the same hook as the Messages page. Marketplace mail opens on the Messages page.
 */
type Row = {
  source: "direct" | "marketplace"; id: string; title: string; counterpart: { name: string }; channel: string | null;
  lastPreview: string; lastFromMe: boolean; lastActivityAt: string | null; unread: number;
};
type Summary = { available: boolean; unread: { total: number }; conversations: Row[] };

export function MessagesPopup({ role }: { role: string }) {
  const pathname = usePathname();
  const [open, setOpen] = React.useState(false);
  const [active, setActive] = React.useState<string | null>(null);
  const [data, setData] = React.useState<Summary | null>(null);
  const inboxHref = role === "freelancer" ? "/freelancer/messages" : "/dashboard/conversations";
  // An agency's threads with freelancers live in Freelancer Pool; the Unified Inbox only holds marketplace messages.
  const allHref = role === "freelancer" ? inboxHref : "/dashboard/pool?tab=messages";
  // Not on the Messages pages themselves (same thing twice) or Agent Fleet (its Copilot sits in that corner).
  const on = Boolean(API_URL) && (role === "freelancer" || role === "admin") && !pathname.startsWith(inboxHref)
    && !pathname.startsWith("/dashboard/agents") && !pathname.startsWith("/freelancer/agents");

  const load = React.useCallback(async () => {
    try {
      const res = await apiFetch("/api/messages/summary");
      if (res.ok) setData((await res.json()) as Summary);
      // An API without this route yet: no popup, rather than one that never loads.
      else if (res.status === 404) setData({ available: false, unread: { total: 0 }, conversations: [] });
    } catch { /* keep the last list */ }
  }, []);
  React.useEffect(() => { if (on) void load(); }, [on, open, load]);
  usePolling(load, open ? 15_000 : 60_000, on);
  React.useEffect(() => {
    if (!on) return;
    window.addEventListener(MESSAGES_CHANGED, load);
    return () => window.removeEventListener(MESSAGES_CHANGED, load);
  }, [on, load]);
  React.useEffect(() => { setOpen(false); }, [pathname]);
  const dockHidden = useFloatingDockHidden() && !open;

  if (!on || data?.available === false) return null;
  const unread = data?.unread.total ?? 0;

  return (
    <>
      {open && (
        <section data-testid="messages-popup" aria-label="Messages"
          className="fixed bottom-20 left-4 z-[45] hidden h-[min(70dvh,30rem)] w-[min(calc(100vw-2rem),22rem)] flex-col overflow-hidden rounded-2xl border bg-card shadow-2xl lg:left-[84px] lg:flex">
          <header className="flex items-center gap-2 border-b px-3 py-2.5">
            {active && <button type="button" onClick={() => setActive(null)} aria-label="Back to conversations"><ArrowLeft className="size-4" /></button>}
            <p className="flex-1 text-sm font-semibold">Messages</p>
            <Link href={allHref} className="text-xs font-medium text-primary hover:underline">Open all</Link>
            <button type="button" onClick={() => setOpen(false)} aria-label="Close messages"><X className="size-4" /></button>
          </header>
          {active ? <Chat threadId={active} /> : (
            <div className="flex-1 overflow-y-auto">
              {!data && <p className="p-4 text-sm text-muted-foreground">Loading…</p>}
              {data && !data.conversations.length && <p className="p-4 text-sm text-muted-foreground">No conversations yet. Start one from the Messages page.</p>}
              <ul className="divide-y">
                {data?.conversations.map((c) => {
                  const body = (
                    <>
                      <span className="flex items-baseline justify-between gap-2">
                        <span className={cn("truncate text-sm", c.unread ? "font-semibold" : "font-medium")}>{c.counterpart.name}</span>
                        <span className="shrink-0 text-[11px] text-muted-foreground">{c.lastActivityAt ? formatRelative(c.lastActivityAt) : ""}</span>
                      </span>
                      <span className="block truncate text-xs text-muted-foreground">{c.channel ? `${c.channel} · ` : ""}{c.title}</span>
                      <span className="flex items-center gap-2 text-xs">
                        <span className={cn("flex-1 truncate", !c.unread && "text-muted-foreground")}>{c.lastFromMe ? "You: " : ""}{c.lastPreview}</span>
                        {c.unread > 0 && <span className="rounded-full bg-destructive px-1.5 text-[10px] font-bold text-destructive-foreground">{c.unread}</span>}
                        {c.source === "marketplace" && <ArrowUpRight className="size-3 text-muted-foreground" />}
                      </span>
                    </>
                  );
                  const row = "block w-full px-3 py-2.5 text-left hover:bg-accent/60";
                  return (
                    <li key={`${c.source}:${c.id}`}>
                      {c.source === "direct"
                        ? <button type="button" className={row} onClick={() => setActive(c.id)}>{body}</button>
                        : <Link href={inboxHref} className={row}>{body}</Link>}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>
      )}
      <button type="button" data-testid="messages-popup-button" onClick={() => { setOpen((v) => !v); setActive(null); }}
        aria-expanded={open} aria-label={unread ? `Messages, ${unread} unread` : "Messages"} inert={dockHidden || undefined}
        className={cn("fixed bottom-[max(1rem,env(safe-area-inset-bottom))] left-4 z-40 hidden size-12 items-center justify-center rounded-full border bg-card text-primary shadow-lg transition-[opacity,transform] duration-200 hover:border-primary/50 lg:left-[84px] lg:flex",
          dockHidden && "pointer-events-none translate-y-3 opacity-0")}>
        <MessagesSquare className="size-5" />
        {unread > 0 && <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">{unread}</span>}
      </button>
    </>
  );
}

function Chat({ threadId }: { threadId: string }) {
  const convo = useConversation(threadId);
  const [draft, setDraft] = React.useState("");
  const end = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [convo.messages]);
  const canSend = convo.thread?.canSend !== false;
  return (
    <>
      <div className="flex-1 space-y-1.5 overflow-y-auto p-3" role="log" aria-live="polite">
        {convo.thread && <p className="truncate pb-1 text-center text-[11px] text-muted-foreground">{convo.thread.counterpart.name} · {convo.thread.title}</p>}
        {convo.error && <p role="alert" className="text-sm text-destructive">{convo.error}</p>}
        {convo.messages.map((m) => (
          <div key={m.id} className={cn("flex", m.fromMe ? "justify-end" : "justify-start")}>
            <div className="max-w-[85%]">
              <p className={cn("whitespace-pre-wrap break-words rounded-2xl px-3 py-1.5 text-sm", m.fromMe ? "bg-primary text-primary-foreground" : "bg-muted", m.pending && "opacity-70")}>
                {m.removed ? "Message removed." : m.body}
              </p>
              {m.failed && <p className="text-[11px] text-destructive">{m.failed} <button type="button" className="underline" onClick={() => convo.retry(m)}>Retry</button></p>}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="flex items-center gap-2 border-t p-2"
        onSubmit={(e) => { e.preventDefault(); if (draft.trim()) { convo.send(draft); setDraft(""); } }}>
        {canSend ? (
          <>
            <input aria-label="Message" value={draft} maxLength={MAX_MESSAGE} disabled={!convo.thread} onChange={(e) => setDraft(e.target.value)}
              placeholder="Write a message…" className="h-9 min-w-0 flex-1 rounded-lg border border-input bg-background px-3 text-sm" />
            <button type="submit" aria-label="Send message" disabled={!draft.trim()} className="rounded-lg bg-primary p-2.5 text-primary-foreground disabled:opacity-50"><Send className="size-4" /></button>
          </>
        ) : <p className="p-1 text-xs text-muted-foreground">{convo.thread?.cannotSendReason || "This conversation is closed."}</p>}
      </form>
    </>
  );
}
