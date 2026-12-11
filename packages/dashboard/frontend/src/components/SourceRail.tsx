import { sourceInfo } from "../lib/sources";
import { RelativeTime } from "./RelativeTime";
import { Tooltip } from "./Tooltip";

export interface RailSource {
  /** Source name as the canon API spells it. */
  source: string;
  /** Count shown after the name: entities answered for, or records held. */
  count?: number;
  /** What the count counts; default "entities". */
  countLabel?: string;
  fetchedAt?: string | null;
  /** True when the answer came from the store rather than this run. */
  cached?: boolean;
}

interface SourceRailProps {
  sources: RailSource[];
  /** Opens the record inspector for this source; set on entity pages. */
  onSelect?: (source: string) => void;
  /** Accessible name of the rail region. */
  label: string;
  /** Stagger the chips left to right; used by the one motion moment. */
  animate?: boolean;
}

/**
 * The row of source chips in strip order that opens the run and entity
 * pages. The rail also defines the strip order of every agreement strip on
 * the page. Hovering or focusing a chip spotlights that source.
 */
export function SourceRail({ sources, onSelect, label, animate = false }: SourceRailProps) {
  return (
    <div
      role={onSelect === undefined ? undefined : "toolbar"}
      aria-label={label}
      className="flex flex-wrap items-center gap-1.5"
    >
      {sources.map((entry, index) => (
        <RailChip
          key={entry.source}
          entry={entry}
          onSelect={onSelect}
          index={animate ? index : undefined}
        />
      ))}
    </div>
  );
}

function RailChip({
  entry,
  onSelect,
  index,
}: {
  entry: RailSource;
  onSelect?: (source: string) => void;
  index?: number;
}) {
  const info = sourceInfo(entry.source);
  const summary = [
    entry.count !== undefined ? `${entry.count.toLocaleString("en-GB")} ${entry.countLabel ?? "entities"}` : null,
    entry.fetchedAt !== undefined && entry.fetchedAt !== null ? <RelativeTime date={entry.fetchedAt} /> : null,
    entry.cached === true ? "stored" : null,
  ]
    .filter(Boolean)
    .map((node, index) => (
      <span key={index} className="text-micro text-muted inline-flex items-center">
        {node}
      </span>
    ));
  const body = (
    <>
      <span aria-hidden className="size-1.5 shrink-0 rounded-[2px]" style={{ background: info.hue }} />
      <span className="font-mono text-micro font-semibold">{info.code}</span>
      <span>{info.title}</span>
      {summary}
    </>
  );
  const style = index === undefined ? undefined : { animationDelay: `${index * 30}ms` };
  const className = `rail-enter inline-flex cursor-pointer items-center gap-1.5 rounded-[var(--radius-small)] border border-transparent px-1.5 py-1 text-label whitespace-nowrap hover:border-border hover:bg-surface-muted`;

  if (onSelect === undefined) {
    return (
      <span data-source={entry.source} className={className} style={style}>
        {body}
      </span>
    );
  }
  return (
    <Tooltip content={`Open the ${info.title} record`}>
      <button type="button" data-source={entry.source} style={style} className={className} onClick={() => onSelect(entry.source)}>
        {body}
      </button>
    </Tooltip>
  );
}
