"use client";
import * as React from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { apiCall } from "@/lib/api";
import { describeError, type ApiDetail } from "@/lib/capital";

/** POST a staff action, toast the outcome (the server's reason when it refuses), refresh on success. */
export function useStaffAction(onDone?: () => void) {
  const { toast } = useToast();
  const [busy, setBusy] = React.useState(false);
  /** `success` is the toast title, or a function of the response for outcomes the status code can't tell apart. */
  const run = React.useCallback(async <T,>(path: string, body: unknown,
    success: string | ((data: T) => { title: string; description?: string; ok: boolean })): Promise<T | null> => {
    setBusy(true);
    const res = await apiCall<T & ApiDetail>(path, body);
    setBusy(false);
    if (!res || res.status >= 400) {
      toast({ title: "Not done", description: describeError(res?.data) || "Can't reach the server." });
      return null;
    }
    const outcome = typeof success === "string" ? { title: success, ok: true } : success(res.data);
    toast({ title: outcome.title, description: outcome.description, variant: outcome.ok ? "success" : undefined });
    onDone?.();
    return res.data;
  }, [toast, onDone]);
  return { busy, run };
}

/** A decision with a written note: the note is required when `requireNote` (rejections, overrides, resolutions). */
export function NoteDialog({ title, description, confirm, destructive, requireNote, minNote = 1, children, onClose, onSubmit }: {
  title: string; description?: React.ReactNode; confirm: string; destructive?: boolean; requireNote?: boolean; minNote?: number;
  children?: React.ReactNode; onClose: () => void; onSubmit: (note: string) => Promise<unknown>;
}) {
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const id = React.useId();
  const short = requireNote && note.trim().length < minNote;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>{title}</DialogTitle>
        {description && <DialogDescription>{description}</DialogDescription>}
      </DialogHeader>
      {children}
      <div className="mt-3 space-y-1.5">
        <Label htmlFor={id}>Note{requireNote ? "" : " (optional)"}</Label>
        <Textarea id={id} rows={3} value={note} onChange={(e) => setNote(e.target.value)}
          placeholder="What you checked and why. Recorded in the audit log; shared with the member when it explains a decision." />
      </div>
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant={destructive ? "destructive" : "default"} disabled={busy || short}
          onClick={async () => { setBusy(true); await onSubmit(note.trim()); setBusy(false); }}>
          {busy && <Loader2 className="animate-spin" />} {confirm}
        </Button>
      </DialogFooter>
    </Dialog>
  );
}

/** Opens one person's case from anywhere in the console. */
export const UserCaseContext = React.createContext<(userId: string) => void>(() => {});

export function UserLink({ userId, label }: { userId: string | null | undefined; label?: string }) {
  const open = React.useContext(UserCaseContext);
  if (!userId) return <span className="text-muted-foreground">—</span>;
  return (
    <button type="button" onClick={() => open(userId)}
      className="font-mono text-xs text-primary underline-offset-2 hover:underline" title="Open this person's case">
      {label ?? userId.slice(0, 10)}
    </button>
  );
}

export function KeyValues({ data }: { data: Record<string, unknown> }) {
  const entries = Object.entries(data ?? {}).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return null;
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
      {entries.map(([k, v]) => (
        <React.Fragment key={k}>
          <dt className="text-muted-foreground">{k.replace(/_/g, " ")}</dt>
          <dd className="break-words">{Array.isArray(v) && v.every((x) => typeof x === "string") ? v.join(" ")
            : typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}

export function Loading() {
  return <p className="py-8 text-center text-sm text-muted-foreground">Loading…</p>;
}

export function Nothing({ children }: { children: React.ReactNode }) {
  return <p className="rounded-lg border border-dashed py-8 text-center text-sm text-muted-foreground">{children}</p>;
}
