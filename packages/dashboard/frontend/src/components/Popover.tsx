import { useEffect, useId, useRef, type ReactNode, type RefObject } from "react";

const POPOVER_SUPPORTED =
  typeof HTMLElement !== "undefined" && "popover" in HTMLElement.prototype;

interface PopoverProps {
  /** Controlled by the parent; `false` closes the popover. */
  open: boolean;
  /** Called when the user dismisses it (Escape or outside click). */
  onClose: () => void;
  /** The popover appears below this element. */
  anchor: RefObject<HTMLElement | null>;
  align?: "start" | "end";
  className?: string;
  children: ReactNode;
}

/**
 * A light-dismiss panel in the top layer (native `popover="auto"`): Escape
 * and outside clicks close it, and the parent learns via `onClose`.
 */
export function Popover({ open, onClose, anchor, align = "start", className = "", children }: PopoverProps) {
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (el === null || !POPOVER_SUPPORTED) return;
    if (open) {
      // The parent may ask for "open" while already open (a second query
      // submit); showPopover would throw on an open popover.
      if (!el.matches(":popover-open")) el.showPopover();
      positionAt(el, anchor, align);
    } else if (el.matches(":popover-open")) {
      el.hidePopover();
    }
  }, [open, anchor, align]);

  // Follow the anchor while open; native popovers do not track layout.
  useEffect(() => {
    if (!open) return;
    const reposition = () => {
      const el = ref.current;
      if (el !== null && el.matches(":popover-open")) positionAt(el, anchor, align);
    };
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [open, anchor, align]);

  useEffect(() => {
    const el = ref.current;
    if (el === null) return;
    // Native popovers fire "toggle", not "close"; light dismiss (Escape or
    // an outside click) must always reach the parent.
    const onToggle = (event: Event) => {
      if ((event as ToggleEvent).newState === "closed") onClose();
    };
    el.addEventListener("toggle", onToggle);
    return () => el.removeEventListener("toggle", onToggle);
  }, [onClose]);

  return (
    <div
      ref={ref}
      id={id}
      popover="auto"
      className={`overlay z-50 p-2 ${className}`}
      hidden={!POPOVER_SUPPORTED && !open ? true : undefined}
    >
      {children}
    </div>
  );
}

function positionAt(el: HTMLElement, anchor: RefObject<HTMLElement | null>, align: "start" | "end") {
  const host = anchor.current;
  if (host === null) return;
  const rect = host.getBoundingClientRect();
  const box = el.getBoundingClientRect();
  let left = align === "start" ? rect.left : rect.right - box.width;
  left = Math.min(Math.max(8, left), window.innerWidth - box.width - 8);
  let top = rect.bottom + 4;
  if (top + box.height > window.innerHeight - 8) {
    top = Math.max(8, rect.top - box.height - 4);
  }
  el.style.left = `${left}px`;
  el.style.top = `${top}px`;
}
