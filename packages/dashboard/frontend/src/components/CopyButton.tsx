import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { Button } from "./Button";

interface CopyButtonProps {
  /** The text to put on the clipboard; a function defers computing it (and any stringify) until the click. */
  value: string | (() => string);
  /** Visible label when idle; default "Copy". */
  label?: string;
  /** Icon-only variant; the label becomes the accessible name. */
  quiet?: boolean;
  size?: "sm" | "md";
  className?: string;
}

/**
 * Pure helper for the VoiceOver duplicate-announcement workaround:
 * alternates a trailing no-break space on non-idle announcements so
 * consecutive identical statuses are announced again.
 */
export function formatCopyDisplay(
  state: "idle" | "copied" | "failed",
  label: string,
  parity: boolean,
): string {
  const message = state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : label;
  return state !== "idle" && parity ? `${message}\u00A0` : message;
}

/**
 * Copy `value` with the Async Clipboard API. The button itself is the live
 * region: "Copied" or "Copy failed" replaces the label for both sighted and
 * screen reader users.
 */
export function CopyButton({ value, label = "Copy", quiet = false, size = "sm", className }: CopyButtonProps) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const [parity, setParity] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearTimeout(timerRef.current);
      timerRef.current = undefined;
    };
  }, []);

  async function copy() {
    clearTimeout(timerRef.current);
    timerRef.current = undefined;
    const text = typeof value === "function" ? value() : value;
    try {
      await navigator.clipboard.writeText(text);
      if (!mountedRef.current) return;
      setState("copied");
      setParity((previous) => !previous);
    } catch {
      if (!mountedRef.current) return;
      setState("failed");
      setParity((previous) => !previous);
    }
    timerRef.current = setTimeout(() => {
      timerRef.current = undefined;
      setState("idle");
    }, 1500);
  }

  const display = formatCopyDisplay(state, label, parity);

  return (
    <Button
      variant="ghost"
      size={size}
      className={className}
      aria-label={quiet ? label : undefined}
      onClick={() => void copy()}
    >
      {state === "copied" ? (
        <Check size={14} aria-hidden />
      ) : (
        <Copy size={14} aria-hidden />
      )}
      {!quiet && <span aria-live="polite">{display}</span>}
      {quiet && (
        <span aria-live="polite" className="sr-only">
          {display}
        </span>
      )}
    </Button>
  );
}
