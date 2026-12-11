import type { InputHTMLAttributes } from "react";

interface CheckboxProps extends InputHTMLAttributes<HTMLInputElement> {
  /** Text shown after the box; the input keeps its accessible name. */
  label: string;
}

/** Native checkbox with the accent color; a label is always required. */
export function Checkbox({ label, className = "", ...rest }: CheckboxProps) {
  return (
    <label className={`inline-flex cursor-pointer items-center gap-2 text-label select-none ${className}`}>
      <input type="checkbox" className="size-4 accent-[var(--signal-orange)]" {...rest} />
      <span>{label}</span>
    </label>
  );
}
