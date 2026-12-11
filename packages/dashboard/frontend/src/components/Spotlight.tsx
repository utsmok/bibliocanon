import { useEffect, useRef, type ReactNode } from "react";

interface SpotlightProviderProps {
  children: ReactNode;
}

/**
 * Hovering or focusing any element with `data-source` highlights every
 * element with the same value and dims the rest. The provider sets one
 * attribute on <html> and a `data-spotlit` attribute on the matching
 * nodes, so the dimming stays pure CSS and any source name works; the
 * rules are not tied to a fixed list of sources.
 */
export function SpotlightProvider({ children }: SpotlightProviderProps) {
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const root = rootRef.current;
    if (root === null) return;
    const html = document.documentElement;
    let lit: Element[] = [];

    const setSpot = (source: string | null) => {
      for (const el of lit) el.removeAttribute("data-spotlit");
      lit = [];
      if (source === null) {
        html.removeAttribute("data-spotlight");
        return;
      }
      html.setAttribute("data-spotlight", source);
      lit = [...root.querySelectorAll(`[data-source="${CSS.escape(source)}"]`)];
      for (const el of lit) el.setAttribute("data-spotlit", "");
    };

    const sourceOf = (target: EventTarget | null): string | null => {
      if (!(target instanceof Element)) return null;
      const marked = target.closest("[data-source]");
      if (marked instanceof HTMLElement) return marked.getAttribute("data-source");
      return null;
    };

    const onOver = (event: Event) => setSpot(sourceOf(event.target));
    const onFocusIn = (event: FocusEvent) => setSpot(sourceOf(event.target));
    const onFocusOut = (event: FocusEvent) => {
      if (event.relatedTarget === null || sourceOf(event.relatedTarget) === null) setSpot(null);
    };
    // Leaving the page (browser chrome, another window) must clear the dim.
    const onLeave = () => setSpot(null);

    root.addEventListener("pointerover", onOver);
    root.addEventListener("pointerleave", onLeave);
    root.addEventListener("focusin", onFocusIn);
    root.addEventListener("focusout", onFocusOut);
    return () => {
      root.removeEventListener("pointerover", onOver);
      root.removeEventListener("pointerleave", onLeave);
      root.removeEventListener("focusin", onFocusIn);
      root.removeEventListener("focusout", onFocusOut);
      setSpot(null);
    };
  }, []);

  return <div ref={rootRef}>{children}</div>;
}
