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
 * Copy `value` with the Async Clipboard API. The button itself is the live
 * region: "Copied" or "Copy failed" replaces the label for both sighted and
 * screen reader users.
 */
export function CopyButton({ value, label = "Copy", quiet = false, size = "sm", className }: CopyButtonProps) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const lastMessage = useRef("");

  async function copy() {
    const text = typeof value === "function" ? value() : value;
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
    setTimeout(() => setState("idle"), 1500);
  }

  const message = state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : label;
  // VoiceOver skips an identical repeated message; a trailing no-break
  // space makes the repeat differ without being read aloud.
  const display = message === lastMessage.current ? `${message}\u00A0` : message;
  useEffect(() => {
    lastMessage.current = message;
  }, [message]);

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
