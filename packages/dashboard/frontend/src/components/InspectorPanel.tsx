import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

interface InspectorPanelProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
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

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) return;
    if (open) {
      openerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      if (window.matchMedia("(min-width: 1280px)").matches) {
        dialog.show();
      } else {
        dialog.showModal();
      }
    } else if (dialog.open) {
      dialog.close();
    }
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
