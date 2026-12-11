import { memo, useEffect, useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import { Button } from "./Button";
import { CopyButton } from "./CopyButton";

interface JsonViewProps {
  /** Any JSON value: object, array, scalar. */
  value: unknown;
  /** Depth expanded when it first renders; deeper levels render on open. */
  initialDepth?: number;
  className?: string;
}

/**
 * Collapsible JSON tree. Children render only when their parent is open,
 * and deep subtrees use `content-visibility: auto`, so a 10k-node object
 * opens without freezing. Search highlights matching keys and values.
 */
export function JsonView({ value, initialDepth = 1, className = "" }: JsonViewProps) {
  const [search, setSearch] = useState("");
  const json = useMemo(() => JSON.stringify(value, null, 2), [value]);
  return (
    <div className={`flex flex-col gap-2 ${className}`}>
      <div className="flex items-center gap-2">
        <input
          type="search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Find a key or value"
          aria-label="Search the JSON"
          className="h-8 w-56 rounded-[var(--radius-base)] border border-border bg-surface px-2 text-label placeholder:text-muted focus:border-accent focus:outline-2 focus:outline-offset-2 focus:outline-accent"
        />
        <CopyButton value={json} size="sm" />
      </div>
      <div className="json-tree overflow-x-auto font-mono text-label leading-relaxed">
        <Node name={null} value={value} path="$" depth={0} initialDepth={initialDepth} search={search.trim()} />
      </div>
    </div>
  );
}

interface NodeProps {
  name: string | null;
  value: unknown;
  path: string;
  depth: number;
  initialDepth: number;
  search: string;
}

/** One tree node; children exist in the DOM only while expanded. */
const Node = memo(function Node({ name, value, path, depth, initialDepth, search }: NodeProps) {
  const isBranch = value !== null && typeof value === "object";
  const [open, setOpen] = useState(() => depth < initialDepth);

  // While searching, branches with a match open themselves.
  useEffect(() => {
    if (search.length > 0 && isBranch && matches(value, search)) setOpen(true);
  }, [search, isBranch, value]);

  if (!isBranch) {
    return (
      <div className="whitespace-pre-wrap break-all">
        {name !== null && <Key>{name}</Key>}
        <Scalar value={value} search={search} />
      </div>
    );
  }

  const entries: [string, unknown][] = Array.isArray(value)
    ? value.map((item, index) => [String(index), item])
    : Object.entries(value);

  const kind = Array.isArray(value) ? "array" : "object";
  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen((previous) => !previous)}
        aria-expanded={open}
        className="inline-flex cursor-pointer items-center gap-0.5 text-left"
      >
        <ChevronRight
          size={12}
          aria-hidden
          className={`shrink-0 text-muted transition-transform duration-150 ${open ? "rotate-90" : ""}`}
        />
        {name !== null && <Key>{name}</Key>}
        <span className="text-muted">
          {kind} ({entries.length})
        </span>
      </button>
      {open && (
        <div data-json-children className="ml-3 border-l border-border pl-2">
          {entries.map(([key, child]) => (
            <Node
              key={key}
              name={key}
              value={child}
              path={`${path}.${key}`}
              depth={depth + 1}
              initialDepth={initialDepth}
              search={search}
            />
          ))}
        </div>
      )}
      {!open && search.length > 0 && matches(value, search) && (
        <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>
          Show matches
        </Button>
      )}
    </div>
  );
});

function Key({ children }: { children: string }) {
  return (
    <>
      <span className="text-accent-text">{children}</span>:{" "}
    </>
  );
}

function Scalar({ value, search }: { value: unknown; search: string }) {
  const text =
    typeof value === "string" ? JSON.stringify(value) : String(value ?? "null");
  const tone =
    typeof value === "string"
      ? "text-agree"
      : typeof value === "number"
        ? "text-minor"
        : "text-muted";
  if (search.length > 0 && text.includes(search)) {
    const index = text.indexOf(search);
    return (
      <span className={tone}>
        {text.slice(0, index)}
        <mark className="rounded-[2px] bg-accent/25 text-inherit">{search}</mark>
        {text.slice(index + search.length)}
      </span>
    );
  }
  return <span className={tone}>{text}</span>;
}

/** True when a subtree contains a key or value containing the search text. */
function matches(value: unknown, search: string): boolean {
  const needle = search.toLowerCase();
  return contains(value, needle);
}

function contains(value: unknown, needle: string): boolean {
  if (typeof value === "string") return value.toLowerCase().includes(needle);
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value).includes(needle);
  }
  if (value === null || value === undefined) return false;
  if (Array.isArray(value)) return value.some((item) => contains(item, needle));
  if (typeof value === "object") {
    return Object.entries(value).some(
      ([key, child]) => key.toLowerCase().includes(needle) || contains(child, needle),
    );
  }
  return false;
}
