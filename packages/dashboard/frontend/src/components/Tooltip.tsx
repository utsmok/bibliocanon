import { cloneElement, useCallback, useEffect, useId, useRef, useState, type ReactElement, type ReactNode } from "react";

const POPOVER_SUPPORTED =
  typeof HTMLElement !== "undefined" && "popover" in HTMLElement.prototype;

interface TooltipProps {
  /** Short supplementary text; never required information only. */
  content: ReactNode;
  /** The trigger element; hover or focus shows the tooltip. */
  children: ReactElement;
}

/**
 * A hover/focus tooltip rendered in the top layer with a native popover,
 * so page overflow never clips it. Escape dismisses; screen readers get
 * the text as the trigger's description.
 */
export function Tooltip({ content, children }: TooltipProps) {
  const id = useId();
  const wrapRef = useRef<HTMLSpanElement>(null);
  const tipRef = useRef<HTMLDivElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [open, setOpen] = useState(false);
  const position = useCallback(() => {
    const wrap = wrapRef.current;
    const tip = tipRef.current;
    if (wrap === null || tip === null) return;
    const rect = wrap.getBoundingClientRect();
    const tipRect = tip.getBoundingClientRect();
    const left = Math.min(
      Math.max(8, rect.left + rect.width / 2 - tipRect.width / 2),
      window.innerWidth - tipRect.width - 8,
    );
    let top = rect.bottom + 6;
    if (top + tipRect.height > window.innerHeight - 8) {
      top = rect.top - tipRect.height - 6;
    }
    tip.style.left = `${left}px`;
    tip.style.top = `${Math.max(8, top)}px`;
  }, []);

  const show = useCallback(() => {
    setOpen(true);
  }, []);

  // Clear the hover delay when the wrapper unmounts mid-hover.
  useEffect(() => cancelTimer, []);

  useEffect(() => {
    const tip = tipRef.current;
    if (tip === null || !POPOVER_SUPPORTED) return;
    if (open) {
      tip.showPopover();
      position();
    } else if (tip.matches(":popover-open")) {
      tip.hidePopover();
    }
  }, [open, position]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const cancelTimer = () => {
    clearTimeout(timer.current);
    timer.current = undefined;
  };

  const child = cloneElement(children as ReactElement<{ "aria-describedby"?: string }>, {
    "aria-describedby": open ? id : undefined,
  });

  return (
    <span
      ref={wrapRef}
      className="inline-flex"
      tabIndex={0}
      onMouseEnter={() => {
        cancelTimer();
        timer.current = setTimeout(show, 300);
      }}
      onMouseLeave={() => {
        cancelTimer();
        setOpen(false);
      }}
      onFocus={show}
      onBlur={() => setOpen(false)}
    >
      {child}
      <div
        ref={tipRef}
        id={id}
        role="tooltip"
        popover="manual"
        hidden={open && !POPOVER_SUPPORTED ? undefined : !open}
        className="overlay z-50 px-2 py-1 text-micro text-text"
        style={POPOVER_SUPPORTED && !open ? { display: "none" } : undefined}
      >
        {content}
      </div>
    </span>
  );
}
