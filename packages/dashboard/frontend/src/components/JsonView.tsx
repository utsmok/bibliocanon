import { memo, useDeferredValue, useEffect, useMemo, useState } from "react";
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
 * opens without freezing. Search highlights matching keys and values,
 * case-insensitively.
 */
export function JsonView({ value, initialDepth = 1, className = "" }: JsonViewProps) {
  const [search, setSearch] = useState("");
  const needle = useDeferredValue(search.trim());
  // One linear pass over the tree per keystroke; nodes then only look up
  // their own path in the index instead of re-walking their whole subtree.
  const index = useMemo(() => indexMatches(value, needle), [value, needle]);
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
        <CopyButton value={() => JSON.stringify(value, null, 2)} size="sm" />
      </div>
      <div className="json-tree overflow-x-auto font-mono text-label leading-relaxed">
        <Node
          name={null}
          value={value}
          path="$"
          depth={0}
          initialDepth={initialDepth}
          needle={needle}
          index={index}
        />
      </div>
    </div>
  );
}

/**
 * Paths with the search text in their key or anywhere below them, from one
 * linear pass over the tree. A node marks its key or value when the text
 * matches locally, so only the subtree set is needed here.
 */
function indexMatches(value: unknown, needle: string): Set<string> {
  const subtree = new Set<string>();
  if (needle.length === 0) return subtree;
  const lower = needle.toLowerCase();
  const walk = (node: unknown, path: string): boolean => {
    const hit =
      (typeof node === "string"
        ? node.toLowerCase().includes(lower)
        : typeof node === "number" || typeof node === "boolean"
          ? String(node).includes(needle)
          : false);
    let found = hit;
    if (node !== null && typeof node === "object") {
      const entries: [string, unknown][] = Array.isArray(node)
        ? node.map((item, index) => [String(index), item])
        : Object.entries(node);
      for (const [key, child] of entries) {
        const childPath = `${path}.${key}`;
        if (key.toLowerCase().includes(lower)) subtree.add(childPath);
        if (walk(child, childPath)) found = true;
      }
    }
    if (found) subtree.add(path);
    return found;
  };
  walk(value, "$");
  return subtree;
}

interface NodeProps {
  name: string | null;
  value: unknown;
  path: string;
  depth: number;
  initialDepth: number;
  /** The lowercased search text; empty when no search is active. */
  needle: string;
  /** Paths with a match in their key or subtree, precomputed in one pass. */
  index: Set<string>;
}

/** One tree node; children exist in the DOM only while expanded. */
const Node = memo(function Node({ name, value, path, depth, initialDepth, needle, index }: NodeProps) {
  const isBranch = value !== null && typeof value === "object";
  const searching = needle.length > 0;
  const subtree = index.has(path);
  const [open, setOpen] = useState(() => depth < initialDepth);

  // While searching, branches with a match below them open themselves.
  useEffect(() => {
    if (searching && isBranch && subtree) setOpen(true);
  }, [searching, isBranch, subtree]);

  if (!isBranch) {
    return (
      <div className="whitespace-pre-wrap break-all">
        {name !== null && <Key name={name} needle={needle} />}
        <Scalar value={value} needle={needle} />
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
        {name !== null && <Key name={name} needle={needle} />}
        <span className="text-muted">
          {kind} ({entries.length})
        </span>
      </button>
      {open && (
        <div data-json-children className="ml-3 border-l border-border pl-2">
          {entries.map(([key, child]) => {
            const childPath = `${path}.${key}`;
            return (
              <Node
                key={key}
                name={key}
                value={child}
                path={childPath}
                depth={depth + 1}
                initialDepth={initialDepth}
                needle={needle}
                index={index}
              />
            );
          })}
        </div>
      )}
      {!open && searching && subtree && (
        <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>
          Show matches
        </Button>
      )}
    </div>
  );
});

/** A key name, with its first case-insensitive match marked. */
function Key({ name, needle }: { name: string; needle: string }) {
  return (
    <>
      <span className="text-accent-text">{marked(name, needle)}</span>
      :{" "}
    </>
  );
}

function Scalar({ value, needle }: { value: unknown; needle: string }) {
  const text =
    typeof value === "string" ? JSON.stringify(value) : String(value ?? "null");
  const tone =
    typeof value === "string"
      ? "text-agree"
      : typeof value === "number"
        ? "text-minor"
        : "text-muted";
  return <span className={tone}>{marked(text, needle)}</span>;
}

/** The text with its first case-insensitive `needle` match in a <mark>. */
function marked(text: string, needle: string) {
  if (needle.length === 0) return text;
  const start = text.toLowerCase().indexOf(needle.toLowerCase());
  if (start === -1) return text;
  const end = start + needle.length;
  return (
    <>
      {text.slice(0, start)}
      <mark className="rounded-[2px] bg-accent/25 text-inherit">{text.slice(start, end)}</mark>
      {text.slice(end)}
    </>
  );
}
