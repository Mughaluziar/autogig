"use client";
/**
 * The floating buttons (AutoBot bottom-right, Messages bottom-left) must never sit on top of what someone is doing.
 * On phones and tablets (below `lg`) they step aside:
 *   - while the page scrolls down (they come back on scroll up, or when the scroll stops near the top),
 *   - while a text field has focus (the on-screen keyboard is up),
 *   - while a page asks for the space, e.g. a sticky save bar (`useClaimFloatingSpace`).
 * On desktop only the last rule applies. Scrolling is watched in the capture phase, so the dashboard's own scrolling
 * <main> counts as well as the window.
 */
import * as React from "react";

const EVENT = "floating-dock:claims";
let claims = 0;

/** While `active`, the floating buttons hide on every screen size (a sticky action bar needs the corner). */
export function useClaimFloatingSpace(active: boolean) {
  React.useEffect(() => {
    if (!active) return;
    claims += 1;
    window.dispatchEvent(new Event(EVENT));
    return () => { claims -= 1; window.dispatchEvent(new Event(EVENT)); };
  }, [active]);
}

const MOBILE = "(max-width: 1023.98px)";
const isTextField = (el: Element | null) =>
  !!el && (el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement && !["checkbox", "radio", "button", "submit", "file", "range", "color"].includes(el.type))
    || (el as HTMLElement).isContentEditable);

/** True when the floating buttons should be out of the way right now. */
export function useFloatingDockHidden(): boolean {
  const [claimed, setClaimed] = React.useState(false);
  const [scrolledAway, setScrolledAway] = React.useState(false);
  const [typing, setTyping] = React.useState(false);

  React.useEffect(() => {
    const sync = () => setClaimed(claims > 0);
    sync();
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);

  React.useEffect(() => {
    const mq = window.matchMedia(MOBILE);
    const last = new WeakMap<EventTarget, number>();
    const onScroll = (e: Event) => {
      if (!mq.matches) { setScrolledAway(false); return; }
      const t = e.target === document ? document.scrollingElement : e.target;
      if (!(t instanceof Element)) return;
      // Only page-sized scrollers count: a sideways chip row or a small list inside a card doesn't.
      if (t.clientHeight < window.innerHeight * 0.5) return;
      const top = t.scrollTop;
      const prev = last.get(t) ?? top;
      last.set(t, top);
      if (top < 64) setScrolledAway(false);
      else if (top - prev > 6) setScrolledAway(true);
      else if (prev - top > 6) setScrolledAway(false);
    };
    const onFocus = () => setTyping(mq.matches && isTextField(document.activeElement));
    const onBlur = () => setTimeout(() => setTyping(mq.matches && isTextField(document.activeElement)), 0);
    window.addEventListener("scroll", onScroll, { capture: true, passive: true });
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", onBlur);
    return () => {
      window.removeEventListener("scroll", onScroll, { capture: true });
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", onBlur);
    };
  }, []);

  return claimed || scrolledAway || typing;
}
