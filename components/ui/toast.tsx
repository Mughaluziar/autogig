"use client";
import * as React from "react";
import { CheckCircle2, Info, X } from "lucide-react";
import { cn } from "@/lib/utils";

type Toast = { id: number; title: string; description?: string; variant?: "default" | "success" };
type ToastContextValue = { toast: (t: Omit<Toast, "id">) => void };
const ToastContext = React.createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = React.useState<Toast[]>([]);
  const toast = React.useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { ...t, id }]);
    setTimeout(() => setToasts((prev) => prev.filter((x: any) => x.id !== id)), 3500);
  }, []);
  return (
    <ToastContext.Provider value={{ toast }}>
      {children}
      {/* Phones: under the top bar, inside the screen edges, clear of the bottom buttons. Larger screens: bottom-right. */}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-3 top-[calc(env(safe-area-inset-top)+4rem)] z-[100] flex flex-col gap-2 sm:inset-x-auto sm:bottom-4 sm:right-4 sm:top-auto sm:w-full sm:max-w-sm">
        {toasts.map((t: any) => (
          <div
            key={t.id}
            role="status"
            className="pointer-events-auto flex animate-fade-in items-start gap-3 rounded-xl border bg-card/95 p-4 shadow-lg backdrop-blur-md"
          >
            {t.variant === "success" ? (
              <CheckCircle2 className="mt-0.5 size-5 text-success" />
            ) : (
              <Info className="mt-0.5 size-5 text-primary" />
            )}
            <div className="flex-1">
              <p className="text-sm font-medium">{t.title}</p>
              {t.description && <p className="text-sm text-muted-foreground">{t.description}</p>}
            </div>
            <button type="button" aria-label="Dismiss" className="-m-1 rounded-md p-1 hover:bg-accent" onClick={() => setToasts((prev) => prev.filter((x: any) => x.id !== t.id))}>
              <X className="size-4 text-muted-foreground" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = React.useContext(ToastContext);
  if (!ctx) return { toast: () => {} };
  return ctx;
}
