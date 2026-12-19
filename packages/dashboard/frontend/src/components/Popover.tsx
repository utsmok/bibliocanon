import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode, type RefObject } from "react";

const POPOVER_SUPPORTED =
  typeof HTMLElement !== "undefined" && "popover" in HTMLElement.prototype;

export const MENU_ITEM_SELECTOR = '[role="menuitem"], [role="menuitemcheckbox"]';

/** Return the enabled menu items inside a menu container. */
export function getMenuItems(container: HTMLElement | null): HTMLElement[] {
  if (container === null) return [];
  return Array.from(container.querySelectorAll<HTMLElement>(MENU_ITEM_SELECTOR)).filter(
    (item) => !item.hasAttribute("disabled") && item.getAttribute("aria-disabled") !== "true",
  );
}

/**
 * Arrow/Home/End/Escape keyboard handler for popover menus. Only focuses
 * elements matching `[role="menuitem"], [role="menuitemcheckbox"]`.
 */
export function handleMenuKeyDown(
  event: KeyboardEvent<HTMLElement>,
  onClose?: () => void,
  anchor?: RefObject<HTMLElement | null>,
): boolean {
  const key = event.key;
  if (key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    onClose?.();
    anchor?.current?.focus();
    return true;
  }
  if (key !== "ArrowDown" && key !== "ArrowUp" && key !== "Home" && key !== "End") {
    return false;
  }
  const items = getMenuItems(event.currentTarget);
  if (items.length === 0) return false;
  event.preventDefault();
  const activeIndex = items.indexOf(document.activeElement as HTMLElement);
  let nextIndex = 0;
  if (key === "ArrowDown") nextIndex = activeIndex < 0 ? 0 : (activeIndex + 1) % items.length;
  else if (key === "ArrowUp") nextIndex = activeIndex < 0 ? items.length - 1 : (activeIndex - 1 + items.length) % items.length;
  else if (key === "Home") nextIndex = 0;
  else if (key === "End") nextIndex = items.length - 1;
  items[nextIndex]?.focus();
  return true;
}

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
 * and outside clicks close it, and the parent learns via `onClose`. When a
 * menu closes, focus returns to the anchor control.
 */
export function Popover({ open, onClose, anchor, align = "start", className = "", children }: PopoverProps) {
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);
  const wasOpenRef = useRef(false);

  useEffect(() => {
    const el = ref.current;
    if (el === null) return;
    if (POPOVER_SUPPORTED) {
      if (open) {
        // The parent may ask for "open" while already open (a second query
        // submit); showPopover would throw on an open popover.
        if (!el.matches(":popover-open")) el.showPopover();
        positionAt(el, anchor, align);
      } else if (el.matches(":popover-open")) {
        el.hidePopover();
      }
    }
    if (open && !wasOpenRef.current) {
      const items = getMenuItems(el);
      if (items.length > 0) items[0]?.focus();
    } else if (!open && wasOpenRef.current) {
      const active = document.activeElement;
      if (active === null || active === document.body || el.contains(active)) {
        anchor.current?.focus();
      }
    }
    wasOpenRef.current = open;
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
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          onClose();
          anchor.current?.focus();
        }
      }}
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
