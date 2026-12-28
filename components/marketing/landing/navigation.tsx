"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Menu, X, Bot } from "lucide-react";
import { ThemeToggle } from "@/components/theme-toggle";

const destinations = [
  ["Features", "features"],
  ["How it works", "how-it-works"],
  ["AI agents", "agents"],
  ["Pricing", "pricing"],
  ["FAQ", "faq"],
];
export function Mark() {
  return (
    <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true" fill="currentColor">
      <path d="m16 2 14 8-14 8L2 10z" />
      <path d="m2 16 4-2.3 10 5.8 10-5.8 4 2.3-14 8z" opacity=".82" />
      <path d="m2 22 4-2.3 10 5.8 10-5.8 4 2.3-14 8z" opacity=".65" />
    </svg>
  );
}
export function Brand() {
  return (
    <a href="#home" className="ag-logo">
      <span>
        <Mark />
      </span>
      AutoGig
    </a>
  );
}

export function Navigation() {
  const [menu, setMenu] = useState(false);
  const [current, setCurrent] = useState("");
  const toggle = useRef<HTMLButtonElement>(null);
  const header = useRef<HTMLElement>(null);
  useEffect(() => {
    const elements = destinations.map(([, id]) => document.getElementById(id));
    const update = () =>
      setCurrent(elements.filter((e) => e && e.getBoundingClientRect().top <= 150).at(-1)?.id ?? "");
    update();
    window.addEventListener("scroll", update, { passive: true });
    const observer = new IntersectionObserver(
      (entries) =>
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("ag-seen");
            observer.unobserve(e.target);
          }
        }),
      { rootMargin: "0px 0px -4%" },
    );
    document.querySelectorAll(".ag-reveal").forEach((el) => observer.observe(el));
    return () => {
      window.removeEventListener("scroll", update);
      observer.disconnect();
    };
  }, []);
  useEffect(() => {
    if (!menu) return;
    const close = (e: Event) => {
      if (!header.current?.contains(e.target as Node)) setMenu(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMenu(false);
        toggle.current?.focus();
      }
    };
    document.addEventListener("keydown", esc);
    document.addEventListener("pointerdown", close);
    document.addEventListener("focusin", close);
    return () => {
      document.removeEventListener("keydown", esc);
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("focusin", close);
    };
  }, [menu]);
  return (
    <header
      ref={header}
      className="ag-head"
      onClick={(e) => {
        if ((e.target as Element).closest("a")) setMenu(false);
      }}
    >
      <div className="ag-bound ag-top">
        <Brand />
        <div className="ag-tools">
          <ThemeToggle />
          <Link className="ag-login" href="/login">
            Sign in
          </Link>
          <Link className="ag-btn ag-primary" data-cta="header-start" href="/signup">
            Start free <ArrowUpRight size={17} />
          </Link>
          <button
            className="ag-menu"
            aria-expanded={menu}
            aria-controls="ag-nav"
            ref={toggle}
            onClick={() => setMenu(!menu)}
            aria-label={menu ? "Close menu" : "Menu"}
          >
            {menu ? <X /> : <Menu />}
          </button>
        </div>
        <nav id="ag-nav" className={menu ? "ag-expanded" : ""} aria-label="Site">
          {destinations.map(([title, id]) => (
            <a key={id} href={"#" + id} aria-current={current === id ? "location" : undefined}>
              {title}
            </a>
          ))}
          <Link className="ag-small" href="/login">
            Sign in <ArrowUpRight size={18} />
          </Link>
          <button
            className="ag-small"
            onClick={() => {
              setMenu(false);
              window.dispatchEvent(new Event("autogig:help"));
            }}
          >
            Ask AutoBot <Bot size={18} />
          </button>
        </nav>
      </div>
    </header>
  );
}
export function Help() {
  return (
    <button className="ag-help" onClick={() => window.dispatchEvent(new Event("autogig:help"))}>
      <Bot size={18} /> Ask AutoBot
    </button>
  );
}
