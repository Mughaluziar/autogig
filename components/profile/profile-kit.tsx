"use client";
/**
 * Pieces shared by the freelancer and agency My Profile pages: the identity header with the completion meter, a skill
 * chip editor, a segmented choice, a rate field and the sticky save bar.
 */
import * as React from "react";
import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { ArrowRight, Camera, Loader2, Plus, Save, Undo2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ChangePhotoButton, PhotoAvatar, RemovePhotoButton, useProfilePhoto } from "@/components/shared/photo-picker";
import { CompletionRing, Eyebrow } from "@/components/shared/kit";
import { useClaimFloatingSpace } from "@/lib/floating-dock";
import { cn } from "@/lib/utils";

export type CompletionItem = { id: string; label: string; done: boolean; target?: string };

/** Share of done items, as a whole percent. */
export const completionOf = (items: CompletionItem[]) => items.length ? Math.round((items.filter((i) => i.done).length / items.length) * 100) : 0;

/** Scroll to a section (and focus its first field) for a completion suggestion. */
export function jumpTo(target?: string) {
  if (!target) return;
  const el = document.getElementById(target);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  const field = el.matches("input,textarea,select,button") ? el : el.querySelector<HTMLElement>("input,textarea,select,button");
  setTimeout(() => field?.focus({ preventScroll: true }), 350);
}

/** The top of a profile page: photo, name, headline, key facts, availability and how complete the profile is. */
export function ProfileIdentity({ name, headline, roleLabel, facts, available, completion, actions }: {
  name: string; headline: string; roleLabel: string; facts: { icon: LucideIcon; text: string }[];
  available?: { on: boolean; label: string } | null; completion: CompletionItem[]; actions?: React.ReactNode;
}) {
  const pct = completionOf(completion);
  const missing = completion.filter((c) => !c.done);
  const photo = useProfilePhoto();
  return (
    <section className="panel aurora relative overflow-hidden rounded-3xl" data-testid="profile-identity">
      <div className="relative z-10 flex flex-col gap-5 p-5 sm:p-6 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex min-w-0 items-center gap-4 sm:gap-5">
          <div className="relative shrink-0">
            <PhotoAvatar name={name || "You"} size={88} className="text-2xl ring-4 ring-background shadow-lg max-sm:!size-[72px]" />
            {available && (
              <span title={available.label} className={cn("absolute bottom-1 right-1 size-4 rounded-full border-[3px] border-card", available.on ? "bg-success" : "bg-muted-foreground/60")} />
            )}
          </div>
          <div className="min-w-0">
            <Eyebrow>{roleLabel}</Eyebrow>
            <h1 className="mt-0.5 truncate text-2xl font-bold tracking-tight sm:text-3xl">{name || "Your name"}</h1>
            <p className={cn("mt-0.5 line-clamp-2 text-sm sm:text-base", headline ? "text-foreground/80" : "italic text-muted-foreground")}>{headline || "Add a headline that says what you do"}</p>
            {(facts.length > 0 || available) && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {available && (
                  <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset",
                    available.on ? "bg-success/10 text-success ring-success/25" : "bg-muted text-muted-foreground ring-border")}>
                    <span className={cn("size-1.5 rounded-full", available.on ? "bg-success" : "bg-muted-foreground/60")} />{available.label}
                  </span>
                )}
                {facts.map((f) => (
                  <span key={f.text} className="inline-flex items-center gap-1.5 rounded-full bg-background/70 px-2.5 py-1 text-xs text-muted-foreground ring-1 ring-inset ring-border">
                    <f.icon className="size-3.5" aria-hidden />{f.text}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
        {actions && <div className="flex flex-wrap gap-2 lg:hidden">{actions}</div>}
      </div>
      <div className="relative z-10 grid gap-4 border-t border-border/50 px-5 py-4 sm:px-6 md:grid-cols-[auto,1fr] md:items-center">
        <div className="flex items-center gap-3">
          <CompletionRing value={pct} size={56} label={`Profile ${pct}% complete`} />
          <div>
            <p className="text-sm font-semibold">{pct === 100 ? "Your profile is complete" : "Profile strength"}</p>
            <p className="text-xs text-muted-foreground">{missing.length ? `${missing.length} thing${missing.length === 1 ? "" : "s"} left to add` : "Nice work. Keep it current."}</p>
          </div>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-1.5 md:justify-end">
          {missing.slice(0, 4).map((m) => (
            <button key={m.id} type="button" onClick={() => jumpTo(m.target)}
              className="inline-flex h-8 items-center gap-1 rounded-full border border-dashed border-primary/40 bg-primary/[0.04] px-3 text-xs font-medium text-primary hover:bg-primary/10">
              <Plus className="size-3.5" aria-hidden />{m.label}
            </button>
          ))}
          {missing.length > 4 && <span className="text-xs text-muted-foreground">+{missing.length - 4} more</span>}
          <span className="flex items-center gap-1.5 md:ml-2">
            <ChangePhotoButton label={photo ? "Change photo" : "Add photo"} className="h-8 gap-1.5 rounded-full" />
            <RemovePhotoButton className="h-8 rounded-full" />
          </span>
        </div>
      </div>
      <p className="relative z-10 flex items-center gap-1.5 border-t border-border/50 px-5 py-2 text-[11px] text-muted-foreground sm:px-6">
        <Camera className="size-3.5" aria-hidden /> Your photo is kept in this browser only and isn&apos;t sent to AutoGig.
      </p>
    </section>
  );
}

/** Skills as removable chips. Enter or comma adds one; Backspace on an empty field removes the last. */
export function ChipEditor({ id, value, onChange, max = 30, placeholder = "Add a skill", suggestions = [], suggestionsLabel }: {
  id: string; value: string[]; onChange: (v: string[]) => void; max?: number; placeholder?: string;
  suggestions?: string[]; suggestionsLabel?: string;
}) {
  const [draft, setDraft] = React.useState("");
  const has = (s: string) => value.some((v) => v.toLowerCase() === s.toLowerCase());
  const add = (raw: string) => {
    const parts = raw.split(",").map((s) => s.trim().slice(0, 40)).filter(Boolean);
    const next = [...value];
    for (const p of parts) if (!next.some((v) => v.toLowerCase() === p.toLowerCase()) && next.length < max) next.push(p);
    onChange(next);
    setDraft("");
  };
  const offered = suggestions.filter((s) => !has(s)).slice(0, 12);
  return (
    <div>
      <div className="flex min-h-12 flex-wrap items-center gap-1.5 rounded-xl border border-input bg-background p-2 focus-within:ring-2 focus-within:ring-ring focus-within:ring-offset-2 ring-offset-background">
        {value.map((s) => (
          <span key={s} className="inline-flex items-center gap-1 rounded-full bg-primary/10 py-1 pl-2.5 pr-1 text-sm font-medium text-primary ring-1 ring-inset ring-primary/20">
            {s}
            <button type="button" onClick={() => onChange(value.filter((v) => v !== s))} aria-label={`Remove ${s}`}
              className="rounded-full p-0.5 hover:bg-primary/15"><X className="size-3.5" /></button>
          </span>
        ))}
        <input id={id} value={draft} onChange={(e) => { const v = e.target.value; if (v.endsWith(",")) add(v); else setDraft(v); }}
          onKeyDown={(e) => {
            if (e.key === "Enter") { e.preventDefault(); if (draft.trim()) add(draft); }
            else if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
          }}
          onBlur={() => { if (draft.trim()) add(draft); }}
          disabled={value.length >= max} placeholder={value.length >= max ? `Up to ${max}` : placeholder} maxLength={40}
          className="h-8 min-w-[8rem] flex-1 bg-transparent px-1.5 text-base outline-none placeholder:text-muted-foreground sm:text-sm" />
      </div>
      <p className="mt-1.5 text-xs text-muted-foreground">{value.length}/{max} · Press Enter or comma to add.</p>
      {offered.length > 0 && (
        <div className="mt-2.5">
          {suggestionsLabel && <p className="mb-1.5 text-xs font-medium text-muted-foreground">{suggestionsLabel}</p>}
          <div className="flex flex-wrap gap-1.5">
            {offered.map((s) => (
              <button key={s} type="button" onClick={() => add(s)} disabled={value.length >= max}
                className="inline-flex h-7 items-center gap-1 rounded-full border border-dashed px-2.5 text-xs text-muted-foreground hover:border-primary/50 hover:text-primary">
                <Plus className="size-3" aria-hidden />{s}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/** A one-of-few choice as a row of buttons (radio semantics). */
export function Segmented<T extends string>({ id, label, value, onChange, options }: {
  id?: string; label: string; value: T; onChange: (v: T) => void; options: { value: T; label: string }[];
}) {
  return (
    <div id={id} role="radiogroup" aria-label={label} className="grid grid-cols-2 gap-1 rounded-xl bg-muted p-1 sm:flex">
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button key={o.value} type="button" role="radio" aria-checked={on} onClick={() => onChange(o.value)}
            className={cn("h-9 flex-1 rounded-lg px-3 text-sm font-medium transition-all",
              on ? "bg-background text-foreground shadow-sm ring-1 ring-border" : "text-muted-foreground hover:text-foreground")}>
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/** A money-per-hour field with a $ prefix and /hour suffix. */
export function RateField({ id, value, onChange, max = 10000 }: { id: string; value: string; onChange: (v: string) => void; max?: number }) {
  return (
    <div className="relative">
      <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm text-muted-foreground">$</span>
      <Input id={id} type="number" inputMode="decimal" min={0} max={max} step="any" value={value} onChange={(e) => onChange(e.target.value)} className="pl-7 pr-16 tabular-nums" />
      <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-sm text-muted-foreground">/ hour</span>
    </div>
  );
}

/**
 * Save and discard, stuck to the bottom of the page while there are unsaved changes. It takes the corner the floating
 * buttons use, so they step aside meanwhile.
 */
export function SaveBar({ dirty, saving, onSave, onDiscard, message, disabled, testId = "profile-save" }: {
  dirty: boolean; saving: boolean; onSave: () => void; onDiscard: () => void; message?: { ok: boolean; text: string } | null;
  disabled?: boolean; testId?: string;
}) {
  useClaimFloatingSpace(dirty);
  return (
    <div className={cn("sticky bottom-0 z-20 -mx-3 mt-2 border-t bg-card/90 px-3 py-3 backdrop-blur-xl transition-shadow sm:-mx-4 sm:px-4 md:mx-0 md:rounded-2xl md:border md:px-5",
      dirty ? "shadow-[0_-8px_24px_-12px_rgba(0,0,0,0.25)]" : "md:shadow-none")}>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className={cn("text-sm", message ? (message.ok ? "text-success" : "text-destructive") : "text-muted-foreground")} role="status" data-testid={message ? "profile-message" : undefined}>
          {message ? message.text : dirty ? "You have unsaved changes." : "All changes saved."}
        </p>
        <div className="grid grid-cols-2 gap-2 sm:flex">
          <Button type="button" variant="outline" onClick={onDiscard} disabled={!dirty || saving}><Undo2 /> Discard</Button>
          <Button type="button" variant="gradient" onClick={onSave} disabled={!dirty || saving || disabled} data-testid={testId}>
            {saving ? <Loader2 className="animate-spin" /> : <Save />} Save profile
          </Button>
        </div>
      </div>
    </div>
  );
}

/** A link-style row that points to another page (Account & data, Job Radar). */
export function LinkRow({ href, icon: Icon, title, body }: { href: string; icon: LucideIcon; title: string; body: string }) {
  return (
    <Link href={href} className="group flex items-center gap-3 rounded-xl border bg-background/50 p-3 transition-colors hover:border-primary/40 hover:bg-primary/[0.04]">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-4" aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">{title}</span>
        <span className="block truncate text-xs text-muted-foreground">{body}</span>
      </span>
      <ArrowRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-primary" aria-hidden />
    </Link>
  );
}
