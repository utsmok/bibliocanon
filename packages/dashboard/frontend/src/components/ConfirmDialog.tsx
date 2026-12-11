import { useEffect, useId, useRef, type ReactNode } from "react";
import { Button } from "./Button";

interface ConfirmDialogProps {
  open: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  title: string;
  /** Exactly what will happen, including what gets deleted. */
  detail: ReactNode;
  /** Label of the destructive button, such as "Delete cache". */
  confirmLabel?: string;
}

/** Modal confirmation for destructive actions, built on the native dialog. */
export function ConfirmDialog({
  open,
  onCancel,
  onConfirm,
  title,
  detail,
  confirmLabel = "Confirm",
}: ConfirmDialogProps) {
  const id = useId();
  const ref = useRef<HTMLDialogElement>(null);
  // Set once the user confirms, so the dialog's own "close" event (fired by
  // the parent closing it) is not mistaken for a cancel.
  const settled = useRef(false);
  const downOnBackdrop = useRef(false);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) return;
    if (open && !dialog.open) {
      settled.current = false;
      dialog.showModal();
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) return;
    const onClosed = () => {
      if (!settled.current) onCancel();
    };
    dialog.addEventListener("close", onClosed);
    return () => dialog.removeEventListener("close", onClosed);
  }, [onCancel]);

  return (
    <dialog
      ref={ref}
      className="m-auto rounded-[var(--radius-base)] border border-border bg-surface p-0 text-text shadow-[var(--shadow-panel)] backdrop:bg-black/35 max-w-[28rem]"
      aria-labelledby={id}
      onMouseDown={(event) => {
        downOnBackdrop.current = event.target === ref.current;
      }}
      onClick={(event) => {
        // Dismiss on a click that starts and lands on the backdrop, so a
        // drag that ends outside does not close the dialog.
        if (event.target === ref.current && downOnBackdrop.current) {
          ref.current?.close();
        }
      }}
    >
      <div className="flex flex-col gap-3 px-5 py-4">
        <h2 id={id} className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
          {title}
        </h2>
        <div className="text-label text-muted">{detail}</div>
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onCancel}>
            Cancel
          </Button>
          <Button
            variant="primary"
            onClick={() => {
              settled.current = true;
              onConfirm();
            }}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </dialog>
  );
}
