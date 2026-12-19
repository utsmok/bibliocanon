import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

interface InspectorPanelProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}

export const INSPECTOR_DESKTOP_QUERY = "(min-width: 1280px)";

/**
 * Re-open `dialog` in modal or non-modal mode when crossing the desktop
 * breakpoint, setting `switchingRef.current` so the close event does not
 * dismiss the panel.
 */
export function switchInspectorMode(
  dialog: Pick<HTMLDialogElement, "open" | "close" | "show" | "showModal">,
  desktop: boolean,
  switchingRef: { current: boolean },
): void {
  if (!dialog.open) return;
  switchingRef.current = true;
  dialog.close();
  if (desktop) {
    dialog.show();
  } else {
    dialog.showModal();
  }
}

/**
 * The record inspector: a non-modal right panel from 1280px, a modal
 * bottom sheet below that. Escape closes it and focus returns to the
 * element that opened it.
 */
export function InspectorPanel({ open, onClose, title, children }: InspectorPanelProps) {
  const id = useId();
  const ref = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const switchingRef = useRef(false);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) return;
    if (open) {
      openerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      if (window.matchMedia(INSPECTOR_DESKTOP_QUERY).matches) {
        dialog.show();
      } else {
        dialog.showModal();
      }
    } else if (dialog.open) {
      switchingRef.current = false;
      dialog.close();
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const dialog = ref.current;
    if (dialog === null) return;
    const media = window.matchMedia(INSPECTOR_DESKTOP_QUERY);
    const onChange = (event: MediaQueryListEvent) => {
      switchInspectorMode(dialog, event.matches, switchingRef);
    };
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [open]);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) return;
    const onCancel = (event: Event) => {
      // Modal sheet: the native cancel would close the dialog element
      // directly; route it through onClose so React stays the owner.
      event.preventDefault();
      onClose();
    };
    const onClosed = () => {
      if (switchingRef.current) {
        switchingRef.current = false;
        return;
      }
      onClose();
      openerRef.current?.focus();
      openerRef.current = null;
    };
    dialog.addEventListener("cancel", onCancel);
    dialog.addEventListener("close", onClosed);
    return () => {
      dialog.removeEventListener("cancel", onCancel);
      dialog.removeEventListener("close", onClosed);
    };
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      // Non-modal dialogs get no native Escape handling.
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <dialog ref={ref} className="inspector" aria-labelledby={id}>
      <div className="flex h-full flex-col">
        <header className="flex items-center justify-between border-b border-border px-4 py-2">
          <h2 id={id} className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close panel"
            className="cursor-pointer rounded-[var(--radius-small)] px-1.5 py-0.5 text-muted hover:bg-surface-muted hover:text-text"
          >
            <X size={15} aria-hidden />
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">{children}</div>
      </div>
    </dialog>
  );
}
