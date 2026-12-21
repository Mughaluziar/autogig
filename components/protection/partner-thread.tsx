"use client";
import * as React from "react";
import { Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { dateOf, useDo, useGet, type Message } from "@/lib/insurer";

/** Message thread of one application, for the customer (`me`) or the provider. `closed` disables sending. */
export function PartnerThread({ base, me, closed }: { base: string; me: "customer" | "provider"; closed?: boolean }) {
  const [version, setVersion] = React.useState(0);
  const res = useGet<{ messages: Message[] }>(`${base}/messages`, version);
  const [body, setBody] = React.useState("");
  const act = useDo();
  const send = async () => {
    const r = await act.run(`${base}/messages`, { body: body.trim() });
    if (r.ok) { setBody(""); setVersion((v) => v + 1); }
  };
  const list = res.data?.messages ?? [];
  return (
    <div className="space-y-3" aria-label="Messages">
      {!res.loaded ? <p role="status" className="text-sm text-muted-foreground">Loading messages…</p>
        : list.length === 0 ? <p className="text-sm text-muted-foreground">No messages yet.</p>
          : <ul className="space-y-2">
            {list.map((m) => (
              <li key={m.id} className={cn("max-w-[85%] rounded-2xl px-3 py-2 text-sm", m.sender === me ? "ml-auto bg-primary/10" : "bg-muted")}>
                <p className="whitespace-pre-wrap break-words">{m.body}</p>
                <p className="mt-1 text-[10px] text-muted-foreground">{m.sender === me ? "You" : m.sender === "provider" ? "Provider" : "Applicant"} · {dateOf(m.createdAt)}</p>
              </li>
            ))}
          </ul>}
      {closed ? <p className="text-xs text-muted-foreground">This application is closed, so the thread is read only.</p> : (
        <div className="space-y-2">
          <Textarea aria-label="Message" value={body} maxLength={2000} onChange={(e) => setBody(e.target.value)} placeholder="Write a message. Do not share passwords or card numbers." rows={2} />
          {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
          <Button size="sm" disabled={!body.trim() || act.busy} onClick={() => void send()}><Send /> Send</Button>
        </div>
      )}
    </div>
  );
}
