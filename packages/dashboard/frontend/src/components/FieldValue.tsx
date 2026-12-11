import { useState } from "react";
import { classifyValue, formatDate, formatNumber, humanize } from "../lib/format";
import { safeUrl } from "../lib/safeUrl";
import { IdentifierLink, PidLink } from "./IdentifierLink";

/** True when a field has nothing to show; rendered as "None". */
export function isEmptyValue(value: unknown): boolean {
  return (
    value === null ||
    value === undefined ||
    value === "" ||
    (Array.isArray(value) && value.length === 0)
  );
}

/** Scalar strings worth showing in a nested-object summary line. */
const SUMMARY_KEYS: Record<string, true> = {
  orcid: true,
  ror: true,
  issn: true,
  issn_l: true,
  doi: true,
  spdx: true,
  award: true,
  url: true,
  version: true,
  language: true,
};

const NAME_KEYS = ["name", "title", "funder_name"];

/** One line per item of a nested-object list: "Name · ORCID · 1 affiliation". */
export function itemSummary(item: unknown): string[] {
  if (typeof item === "string") return [item];
  if (typeof item !== "object" || item === null) return [String(item)];
  const obj = item as Record<string, unknown>;
  const parts: string[] = [];
  for (const key of NAME_KEYS) {
    if (typeof obj[key] === "string" && obj[key] !== "") parts.push(obj[key] as string);
  }
  const author = obj.author;
  if (typeof author === "object" && author !== null && typeof (author as Record<string, unknown>).display_name === "string") {
    parts.push((author as Record<string, unknown>).display_name as string);
  }
  for (const [key, value] of Object.entries(obj)) {
    if (NAME_KEYS.includes(key)) continue;
    if (SUMMARY_KEYS[key] === true && typeof value === "string" && value !== "") parts.push(value);
    if (key === "affiliations" && Array.isArray(value) && value.length > 0) {
      parts.push(`${value.length} affiliation${value.length === 1 ? "" : "s"}`);
    }
  }
  return parts.slice(0, 4);
}

/** An object that only carries an identifier: `{scheme, value}`. */
function pidOf(obj: Record<string, unknown>): string | null {
  if (typeof obj.scheme === "string" && typeof obj.value === "string") return `${obj.scheme}:${obj.value}`;
  return null;
}

/** An OrgRef (`ror`) or PersonRef (`orcid`) with its identifier. */
function refPid(obj: Record<string, unknown>): { scheme: string; value: string } | null {
  if (typeof obj.ror === "string" && obj.ror !== "") return { scheme: "ror", value: obj.ror };
  if (typeof obj.orcid === "string" && obj.orcid !== "") return { scheme: "orcid", value: obj.orcid };
  return null;
}

/** A `{year, month, day}` object as a partial date string. */
function dateOf(obj: Record<string, unknown>): string | null {
  const year = obj.year;
  if (typeof year !== "number") return null;
  const month = typeof obj.month === "number" ? String(obj.month).padStart(2, "0") : undefined;
  const day = typeof obj.day === "number" ? String(obj.day).padStart(2, "0") : undefined;
  return month === undefined ? String(year) : `${year}-${month}${day === undefined ? "" : `-${day}`}`;
}

function ScalarValue({ value }: { value: string }) {
  const kind = classifyValue(value);
  if (kind === "url") {
    const href = safeUrl(value);
    if (href !== null) {
      return (
        <a href={href} target="_blank" rel="noreferrer" className="break-all text-accent-text hover:underline">
          {value}
        </a>
      );
    }
    return <span className="break-all">{value}</span>;
  }
  if (kind === "doi" || kind === "orcid" || kind === "ror" || kind === "issn") {
    return <IdentifierLink scheme={kind} value={value} />;
  }
  if (kind === "date") return <span>{formatDate(value)}</span>;
  if (/^[a-z]+:[^\s]+$/i.test(value) && !value.includes("://")) {
    return <PidLink pid={value} />;
  }
  return <span>{value}</span>;
}

function Scalar({ value, name, compact, showAllLabel }: { value: unknown; name?: string; compact: boolean; showAllLabel: string }) {
  if (typeof value === "boolean") return <span>{value ? "Yes" : "No"}</span>;
  if (typeof value === "number") {
    return <span className="tabular-nums">{name !== undefined && name.includes("year") ? String(value) : formatNumber(value)}</span>;
  }
  if (typeof value === "string") {
    if (compact) {
      return <span className="block truncate">{value}</span>;
    }
    return value.length > 160 || value.includes("\n") ? (
      <LongText text={value} showAllLabel={showAllLabel} />
    ) : (
      <ScalarValue value={value} />
    );
  }
  if (typeof value !== "object" || value === null) return <span>{String(value)}</span>;
  const pid = pidOf(value as Record<string, unknown>);
  if (pid !== null) return <PidLink pid={pid} />;
  const ref = refPid(value as Record<string, unknown>);
  if (ref !== null) {
    const name = typeof (value as Record<string, unknown>).name === "string" ? (value as Record<string, unknown>).name as string : "";
    return (
      <span className="inline-flex flex-wrap items-baseline gap-x-2">
        {name !== "" && <span>{name}</span>}
        <IdentifierLink scheme={ref.scheme} value={ref.value} />
      </span>
    );
  }
  const date = dateOf(value as Record<string, unknown>);
  if (date !== null) return <span>{formatDate(date)}</span>;
  // Crossref-style partial dates: {date_parts: [[2019, 2, 13]]}.
  const parts = (value as Record<string, unknown>).date_parts;
  if (Array.isArray(parts) && Array.isArray(parts[0])) {
    const [year, month, day] = (parts[0] as unknown[]).map((entry) => (typeof entry === "number" ? entry : null));
    if (year !== null) {
      const iso =
        month === null
          ? String(year)
          : `${year}-${String(month).padStart(2, "0")}${day === null ? "" : `-${String(day).padStart(2, "0")}`}`;
      return <span>{formatDate(iso)}</span>;
    }
  }
  const summary = itemSummary(value).join(" · ");
  if (summary !== "") return <span className={compact ? "block truncate" : ""}>{summary}</span>;
  // An object with nothing recognizable: show its keys, or an entry count
  // when there are too many keys to list.
  const allKeys = Object.keys(value as Record<string, unknown>);
  const keys = allKeys.slice(0, 4).join(", ");
  if (allKeys.length > 4) {
    return (
      <span className="font-mono text-label text-muted" title={keys}>
        {"{ "}
        {allKeys.length} entries
        {" }"}
      </span>
    );
  }
  return (
    <span className="font-mono text-label text-muted" title={keys}>
      {"{ "}
      {keys}
      {" }"}
    </span>
  );
}

/** Long text clamped to three lines until "Show all". */
function LongText({ text, showAllLabel }: { text: string; showAllLabel: string }) {
  const [expanded, setExpanded] = useState(false);
  if (expanded) {
    return (
      <span className="whitespace-pre-wrap">
        {text}
        <button type="button" onClick={() => setExpanded(false)} className="ml-1 text-accent-text hover:underline">
          Show less
        </button>
      </span>
    );
  }
  return (
    <span className="block">
      <span className="line-clamp-3 whitespace-pre-wrap">{text}</span>
      <button type="button" aria-label={showAllLabel} onClick={() => setExpanded(true)} className="text-accent-text hover:underline">
        Show all
      </button>
    </span>
  );
}

const CHIP_LIMIT = 6;
const ITEM_LIMIT = 10;

function ListValue({ value, compact }: { value: unknown[]; compact: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const allPlain = value.every((item) => typeof item === "string" || typeof item === "number");

  if (compact) {
    const shown = value.slice(0, 3).map((item) => itemSummary(item).join(" "));
    const rest = value.length - shown.length;
    return (
      <span className="block truncate">
        {shown.join(" · ")}
        {rest > 0 ? ` · +${rest} more` : ""}
      </span>
    );
  }

  if (allPlain && value.length <= CHIP_LIMIT && !expanded) {
    return (
      <span className="flex flex-wrap gap-1">
        {value.map((item, index) => (
          <span
            key={index}
            className="rounded-[var(--radius-small)] bg-surface-muted px-1.5 py-0.5 text-label"
          >
            <ScalarValue value={String(item)} />
          </span>
        ))}
      </span>
    );
  }

  const objects = value.filter((item) => typeof item === "object" && item !== null && !(item instanceof Date));
  const limit = expanded ? value.length : objects.length > 0 ? ITEM_LIMIT : CHIP_LIMIT;
  const hidden = value.length - limit;

  return (
    <span className="flex flex-col gap-0.5">
      {value.slice(0, limit).map((item, index) => {
        const summary = itemSummary(item);
        const itemPid = typeof item === "object" && item !== null ? pidOf(item as Record<string, unknown>) : null;
        const body =
          itemPid !== null ? (
            <PidLink pid={itemPid} />
          ) : typeof item === "object" && item !== null ? (
            <span className="flex flex-wrap items-baseline gap-x-2">
              {summary.map((part, partIndex) => (
                <span key={partIndex} className={partIndex === 0 ? "" : "text-muted"}>
                  <ScalarValue value={part} />
                </span>
              ))}
            </span>
          ) : (
            <ScalarValue value={String(item)} />
          );
        return objects.length > 0 ? (
          <span key={index} className="block truncate">
            {body}
          </span>
        ) : (
          <span key={index}>{body}</span>
        );
      })}
      {hidden > 0 && (
        <button type="button" onClick={() => setExpanded(true)} className="self-start text-accent-text hover:underline">
          +{hidden} more
        </button>
      )}
    </span>
  );
}

export interface FieldValueProps {
  /** The JSON value of one field. */
  value: unknown;
  /** The field's exact name; used in labels of the expand controls. */
  name?: string;
  /** One-line rendering for table cells and dense lists. */
  compact?: boolean;
}

/**
 * One value formatted by its type: identifiers link to their authority,
 * long text clamps to three lines, lists wrap as chips, nested objects
 * (authors, venue, funder) summarize to one line per item, empty values
 * read "None" in slate.
 */
export function FieldValue({ value, name, compact = false }: FieldValueProps) {
  if (isEmptyValue(value)) {
    return <span className="text-muted">None</span>;
  }
  const showAllLabel = name === undefined ? "Show all" : `Show all of ${humanize(name)}`;
  if (Array.isArray(value)) {
    return <ListValue value={value} compact={compact} />;
  }
  return <Scalar value={value} name={name} compact={compact} showAllLabel={showAllLabel} />;
}

export interface FieldListProps {
  /** The facts of one record, as the client model stores them. */
  data: Record<string, unknown>;
  /** Skip entries without a value; default false. */
  hideEmpty?: boolean;
  /** Field name to description, shown in muted text under the value. */
  docs?: Record<string, string>;
}

/** A key-value list of facts with humanized labels; used by the inspector. */
export function FieldList({ data, hideEmpty = false, docs }: FieldListProps) {
  const entries = Object.entries(data).filter(([key, value]) => {
    if (hideEmpty && isEmptyValue(value)) return false;
    return key !== "kind";
  });
  if (entries.length === 0) {
    return <p className="text-label text-muted">No facts stored for this record.</p>;
  }
  return (
    <dl className="grid grid-cols-[minmax(10rem,12rem)_1fr] gap-x-3 gap-y-1.5 text-body">
      {entries.map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="text-label font-medium text-muted" title={key}>
            {humanize(key)}
          </dt>
          <dd className="min-w-0">
            <FieldValue value={value} name={key} />
            {docs?.[key] !== undefined && <p className="text-micro text-muted">{docs[key]}</p>}
          </dd>
        </div>
      ))}
    </dl>
  );
}
