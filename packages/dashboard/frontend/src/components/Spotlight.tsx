import { useEffect, useRef, type ReactNode } from "react";

interface SpotlightProviderProps {
  children: ReactNode;
}

/**
 * Hovering or focusing any element with `data-source` highlights every
 * element with the same value and dims the rest. The provider only sets
 * one attribute on <html>; the dimming is pure CSS, so hovering costs no
 * React render.
 */
export function SpotlightProvider({ children }: SpotlightProviderProps) {
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const root = rootRef.current;
    if (root === null) return;
    const html = document.documentElement;

    const setSpot = (source: string | null) => {
      if (source === null) {
        html.removeAttribute("data-spotlight");
      } else {
        html.setAttribute("data-spotlight", source);
      }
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

    root.addEventListener("pointerover", onOver);
    root.addEventListener("focusin", onFocusIn);
    root.addEventListener("focusout", onFocusOut);
    return () => {
      root.removeEventListener("pointerover", onOver);
      root.removeEventListener("focusin", onFocusIn);
      root.removeEventListener("focusout", onFocusOut);
      setSpot(null);
    };
  }, []);

  return <div ref={rootRef}>{children}</div>;
}
