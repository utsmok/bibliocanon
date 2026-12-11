import type { InputHTMLAttributes } from "react";

/** Text input (card fill, hairline border, 36px, orange focus ring). */
export function Input({ className = "", ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={`h-9 w-full rounded-[var(--radius-base)] border border-border bg-surface px-2.5 text-body text-text placeholder:text-muted hover:border-slate-400 focus:border-accent focus:outline-2 focus:outline-offset-2 focus:outline-accent disabled:opacity-50 ${className}`}
      {...rest}
    />
  );
}
