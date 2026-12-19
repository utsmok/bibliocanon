import { sourceInfo } from "../lib/sources";
import { Tooltip } from "./Tooltip";

/** State of one source's mark in an agreement strip (DESIGN.md). */
export type SourceState = "chosen" | "agree" | "minor" | "conflict" | "silent" | "absent";

const STATE_LABEL: Record<SourceState, string> = {
  chosen: "Chosen",
  agree: "Agrees",
  minor: "Differs, minor",
  conflict: "Differs",
  silent: "Has the record, no value",
  absent: "No record",
};

function markClasses(state: SourceState): string {
  switch (state) {
    case "chosen":
      return "bg-accent text-on-accent";
    case "agree":
      return "bg-surface-muted text-text ring-1 ring-inset ring-[color:var(--color-text)]";
    case "minor":
      return "bg-surface text-minor ring-1 ring-inset ring-[color:var(--color-minor)]";
    case "conflict":
      return "bg-surface text-conflict ring-2 ring-inset ring-[color:var(--color-conflict)]";
    case "silent":
      return "border border-dashed border-control text-muted";
    case "absent":
      return "invisible";
  }
}

interface SourceMarkProps {
  /** Source name, such as `crossref`. */
  source: string;
  state: SourceState;
  /** Overrides the state's words in the tooltip and accessible name. */
  label?: string;
}

/**
 * The small rounded square with the source's two-letter code. Shape and
 * color repeat the state so the strip reads without color; the accessible
 * name spells the state ("Crossref: differs"). `data-source` powers the
 * page-wide spotlight.
 */
export function SourceMark({ source, state, label }: SourceMarkProps) {
  const info = sourceInfo(source);
  const title = sourceInfo(source).title;
  const words = label ?? STATE_LABEL[state];
  return (
    <Tooltip content={`${title}: ${words}`}>
      <span
        role="img"
        aria-label={`${title}: ${words}`}
        data-source={source}
        className={`relative inline-flex size-[18px] items-center justify-center rounded-[3px] font-mono text-[9px] leading-none font-semibold select-none ${markClasses(state)}`}
      >
        {info.code}
        {(state === "minor" || state === "conflict") && (
          <span
            aria-hidden
            className={`absolute top-0.5 right-0.5 size-1 rounded-full ${
              state === "conflict" ? "bg-conflict" : "bg-minor"
            }`}
          />
        )}
      </span>
    </Tooltip>
  );
}

interface AgreementStripProps {
  /** Marks in fixed display order: the order the sources first appear in. */
  entries: { source: string; state: SourceState }[];
  /** Optional per-mark accessible-name override (for example "answered"). */
  labels?: Record<string, string>;
  /** Stagger the marks in source order; the one motion moment of the app. */
  animate?: boolean;
}

/** The row of source marks next to a fused value, in fixed page order. */
export function AgreementStrip({ entries, labels, animate = false }: AgreementStripProps) {
  return (
    <span className="inline-flex items-center gap-0.5 align-middle">
      {entries.map((entry, index) => (
        <span
          key={entry.source}
          className={animate ? "mark-enter" : undefined}
          style={animate ? { animationDelay: `${index * 30}ms` } : undefined}
        >
          <SourceMark source={entry.source} state={entry.state} label={labels?.[entry.source]} />
        </span>
      ))}
    </span>
  );
}

interface SourceChipProps {
  source: string;
  /** Marks the chip as filtered or selected. */
  active?: boolean;
  /** Renders the two-letter source code instead of the full title. */
  compact?: boolean;
  onClick?: () => void;
}

/** Source name with its 6px hue swatch; `data-source` powers the spotlight. */
export function SourceChip({ source, active = false, compact = false, onClick }: SourceChipProps) {
  const info = sourceInfo(source);
  const body = (
    <>
      <span
        aria-hidden
        className="size-1.5 shrink-0 rounded-[2px]"
        style={{ background: info.hue }}
      />
      {compact ? info.code : info.title}
    </>
  );
  const compactProps = compact
    ? { title: info.title, "aria-label": info.title }
    : {};
  if (onClick === undefined) {
    return (
      <span
        data-source={source}
        className={`inline-flex items-center gap-1.5 whitespace-nowrap ${compact ? "font-mono text-micro font-semibold" : "text-label"}`}
        {...compactProps}
      >
        {body}
      </span>
    );
  }
  return (
    <button
      type="button"
      data-source={source}
      onClick={onClick}
      aria-pressed={active}
      className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[var(--radius-small)] px-1.5 py-0.5 whitespace-nowrap hover:bg-surface-muted ${compact ? "font-mono text-micro font-semibold" : "text-label"} ${active ? "bg-surface-muted font-medium" : ""}`}
      {...compactProps}
    >
      {body}
    </button>
  );
}
