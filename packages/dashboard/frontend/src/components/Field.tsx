import { cloneElement, isValidElement, useId, type ReactElement, type ReactNode } from "react";
import { humanize } from "../lib/format";

interface FieldProps {
  /** Human label; the raw field name goes in the tooltip. */
  label?: string;
  /** The exact field name, shown in the tooltip when it differs from the label. */
  name?: string;
  hint?: ReactNode;
  error?: ReactNode;
  /** Rendered under the label: the input, select, or textarea. */
  children: ReactNode;
  /** Extra description text beside the label (for example the origin). */
  aside?: ReactNode;
}

/**
 * Label, hint, and error wiring for one control. The child element receives
 * the generated id and aria-describedby automatically.
 */
export function Field({ label, name, hint, error, aside, children }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const child =
    isValidElement(children) && typeof children !== "string"
      ? cloneElement(children as ReactElement<{ id?: string; "aria-describedby"?: string }>, {
          id,
          "aria-describedby": [hint ? hintId : null, error ? errorId : null]
            .filter(Boolean)
            .join(" ") || undefined,
        })
      : children;

  const labelNode = label ?? (name ? humanize(name) : null);
  return (
    <div className="flex flex-col gap-1">
      {labelNode !== null && (
        <div className="flex items-baseline justify-between gap-2">
          <label htmlFor={id} className="text-label font-medium text-text" title={name}>
            {labelNode}
          </label>
          {aside !== undefined && <span className="text-micro text-muted">{aside}</span>}
        </div>
      )}
      {child}
      {hint !== undefined && (
        <p id={hintId} className="text-micro text-muted">
          {hint}
        </p>
      )}
      {error !== undefined && (
        <p id={errorId} className="text-micro text-conflict" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
