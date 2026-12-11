import type { SelectHTMLAttributes } from "react";

/** Native select, styled like Input. Use for enums and long option lists. */
export function Select({ className = "", children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={`h-9 w-full rounded-[var(--radius-base)] border border-border bg-surface px-2.5 text-body text-text hover:border-slate-400 focus:border-accent focus:outline-2 focus:outline-offset-2 focus:outline-accent disabled:opacity-50 ${className}`}
      {...rest}
    >
      {children}
    </select>
  );
}
