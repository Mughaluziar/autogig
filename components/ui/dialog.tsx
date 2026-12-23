"use client";
import * as React from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

/** Open dialogs, oldest first: Escape closes only the one on top. */
const openDialogs: symbol[] = [];

export function Dialog({
  open,
  onOpenChange,
  children,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  children: React.ReactNode;
}) {
  const close = React.useRef(onOpenChange);
  close.current = onOpenChange;                   // callers pass a new function each render; the order must not change
  React.useEffect(() => {
    if (!open) return;
    const id = Symbol();
    openDialogs.push(id);
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && openDialogs.at(-1) === id) setTimeout(() => close.current(false)); };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); openDialogs.splice(openDialogs.indexOf(id), 1); };
  }, [open]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4">
      <div className="absolute inset-0 animate-fade-in bg-black/50 backdrop-blur-sm" onClick={() => onOpenChange(false)} />
      <div role="dialog" aria-modal="true" className="relative z-10 w-full max-h-[92dvh] animate-slide-up overflow-y-auto overscroll-contain rounded-t-2xl border bg-card p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-xl sm:max-w-lg sm:animate-scale-in sm:rounded-xl sm:p-6">
        <button
          onClick={() => onOpenChange(false)}
          aria-label="Close"
          className="absolute right-3 top-3 rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
        >
          <X className="size-5" />
        </button>
        {children}
      </div>
    </div>
  );
}

export function DialogHeader({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("mb-4 space-y-1.5", className)}>{children}</div>;
}
export function DialogTitle({ className, children }: { className?: string; children: React.ReactNode }) {
  return <h2 className={cn("text-lg font-semibold", className)}>{children}</h2>;
}
export function DialogDescription({ className, children }: { className?: string; children: React.ReactNode }) {
  return <p className={cn("text-sm text-muted-foreground", className)}>{children}</p>;
}
export function DialogFooter({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("mt-6 flex justify-end gap-2", className)}>{children}</div>;
}
