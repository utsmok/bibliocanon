import type { TextareaHTMLAttributes } from "react";

/** Multi-line input for JSON values, string lists, and long text. */
export function Textarea({ className = "", rows = 3, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      rows={rows}
      className={`w-full rounded-[var(--radius-base)] border border-border bg-surface px-2.5 py-1.5 font-mono text-label text-text placeholder:text-muted hover:border-slate-400 focus:border-accent focus:outline-2 focus:outline-offset-2 focus:outline-accent disabled:opacity-50 ${className}`}
      {...rest}
    />
  );
}
