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

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) return;
    const onClosed = () => onCancel();
    dialog.addEventListener("close", onClosed);
    return () => dialog.removeEventListener("close", onClosed);
  }, [onCancel]);

  return (
    <dialog ref={ref} className="rounded-[var(--radius-base)] border border-border bg-surface p-0 text-text shadow-[var(--shadow-panel)] backdrop:bg-black/35 max-w-[28rem]" aria-labelledby={id}>
      <div className="flex flex-col gap-3 px-5 py-4">
        <h2 id={id} className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
          {title}
        </h2>
        <div className="text-label text-muted">{detail}</div>
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onCancel}>
            Cancel
          </Button>
          <Button variant="primary" onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </dialog>
  );
}
