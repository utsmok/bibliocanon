import { useState, type ReactNode } from "react";
import type { EntityView, FieldView } from "../../../api/types";
import { IdentifierLink, PidLink } from "../../../components/IdentifierLink";
import { Disclosure } from "../../../components/Disclosure";
import { ComparisonPanel } from "../../../components/ComparisonPanel";
import { SourceChip } from "../../../components/SourceMark";
import { TableWrap, Table, Thead, Th, Tr, Td } from "../../../components/DataTable";
import { sourceInfo } from "../../../lib/sources";
import { formatNumber } from "../../../lib/format";
import { safeHttpUrl } from "../links";
import { ResolveLink } from "./ResolveLink";
import {
  asArray,
  asString,
  type OrgRefView,
  type PersonRefView,
  type SourceMetricsView,
  type TopicSchemeGroup,
  type WorkRefView,
  metricSources,
  schemeLabel,
  sourceMetrics,
} from "../../../lib/canonview";

/** One titled block of the overview; blocks with no data are not rendered. */
export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">{title}</h2>
      {children}
    </section>
  );
}

export interface Fact {
  label: string;
  value: ReactNode;
}

/** A label and value list: two columns on wide screens, stacked on phones. */
export function FactList({ facts }: { facts: Fact[] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-4 gap-y-1.5 sm:grid-cols-[10rem_minmax(0,1fr)]">
      {facts.map((fact) => (
        <div key={fact.label} className="contents">
          <dt className="text-label text-muted">{fact.label}</dt>
          <dd className="min-w-0 text-label">{fact.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export interface MetricColumn {
  label: string;
  align?: "left" | "right";
  get: (metrics: SourceMetricsView) => ReactNode;
}

/** Per-source metrics side by side; hidden when no source reported anything. */
export function SourceTable({
  metrics,
  order,
  columns,
}: {
  metrics: unknown;
  order: string[];
  columns: MetricColumn[];
}) {
  const sources = metricSources(metrics, order);
  if (sources.length === 0) return null;
  const rowsData = sources
    .map((source) => {
      const view = sourceMetrics(metrics, source);
      if (view === null) return null;
      const cells = columns.map((column) => column.get(view));
      if (cells.every((cell) => cell === "" || cell === null || cell === undefined)) return null;
      return { source, cells };
    })
    .filter((row): row is { source: string; cells: ReactNode[] } => row !== null);
  // Metrics exist but none of this table's columns: no table at all.
  if (rowsData.length === 0) return null;
  return (
    <TableWrap label="Values by source">
      <Table dense>
        <Thead>
          <Tr>
            <Th scope="col">Source</Th>
            {columns.map((column) => (
              <Th key={column.label} scope="col" className={column.align === "left" ? "" : "text-right"}>
                {column.label}
              </Th>
            ))}
          </Tr>
        </Thead>
        <tbody>
          {rowsData.map(({ source, cells }) => (
            <Tr key={source}>
              <Td><SourceChip source={source} /></Td>
              {cells.map((cell, index) => {
                const column = columns[index];
                if (column === undefined) return null;
                return (
                  <Td key={column.label} className={column.align === "left" ? "" : "text-right tabular-nums"}>
                    {cell}
                  </Td>
                );
              })}
            </Tr>
          ))}
        </tbody>
      </Table>
    </TableWrap>
  );
}

/**
 * The per-source comparison of one list field, reusing the field row's
 * evidence panel; hidden when no source reported a value. Wide tables
 * scroll inside the disclosure instead of stretching the page.
 */
export function CompareBySource({
  field,
  view,
  order,
  onOpenRecord,
}: {
  field: FieldView | undefined;
  view: EntityView;
  order: string[];
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
}) {
  if (field === undefined || Object.keys(field.values).length === 0) return null;
  return (
    <Disclosure summary="Compare by source">
      <div className="overflow-x-auto">
        <ComparisonPanel field={field} sources={view.sources} order={order} kind={view.kind} onOpenRecord={onOpenRecord} />
      </div>
    </Disclosure>
  );
}

/** Name with ROR id (resolve in Canon; icon opens ror.org) and country. */
export function OrgRefInline({ org }: { org: OrgRefView }) {
  return (
    <span className="inline-flex flex-wrap items-baseline gap-x-2">
      <span>{org.name ?? "Unknown organization"}</span>
      {org.ror !== null && <ResolveLink scheme="ror" value={org.ror}><span className="font-mono text-label">{org.ror}</span></ResolveLink>}
      {org.country !== null && <span className="text-muted">{org.country}</span>}
    </span>
  );
}

/** Name with ORCID id (resolve in Canon; icon opens orcid.org). An unconfirmed ORCID is marked as such. */
export function PersonRefInline({ person }: { person: PersonRefView }) {
  return (
    <span className="inline-flex flex-wrap items-baseline gap-x-2">
      {person.name !== null && <span>{person.name}</span>}
      {person.orcid !== null && (
        <ResolveLink scheme="orcid" value={person.orcid}>
          <span className="font-mono text-label">{person.orcid}</span>
        </ResolveLink>
      )}
      {person.orcidPending && <span className="text-micro text-muted">ORCID not confirmed</span>}
    </span>
  );
}

/** Topics grouped by scheme: group label, then name, term id, score, sources. */
export function TopicGroups({ groups }: { groups: TopicSchemeGroup[] }) {
  return (
    <div className="flex flex-col gap-3">
      {groups.map((group) => (
        <div key={group.scheme ?? ""} className="flex flex-col gap-1">
          <h3 className="text-label font-medium">{schemeLabel(group.scheme)}</h3>
          <FirstN
            items={group.topics.map((topic, index) => (
              <li key={`${topic.scheme}:${topic.name}:${index}`} className="flex flex-wrap items-baseline gap-x-2 text-label">
                <span>{topic.name}</span>
                {topic.id !== null && <TopicId scheme={topic.scheme} id={topic.id} />}
                {topic.score !== null && topic.score !== 0 && (
                  <span className="tabular-nums text-muted">score {topic.score.toFixed(2)}</span>
                )}
                {topic.sources.length > 0 && (
                  <span className="text-micro text-muted">
                    {topic.sources.map((source) => sourceInfo(source).title).join(", ")}
                  </span>
                )}
              </li>
            ))}
            wrap={(children) => <ul className="flex flex-col gap-1">{children}</ul>}
          />
        </div>
      ))}
    </div>
  );
}

/** A topic term's id within its scheme, linked where an authority page exists. */
function TopicId({ scheme, id }: { scheme: string | null; id: string }) {
  const safe = safeHttpUrl(id);
  if (safe !== null) {
    return (
      <a href={safe} target="_blank" rel="noreferrer" className="text-accent-text hover:underline">
        {id}
      </a>
    );
  }
  if (scheme === "mesh" && /^[A-Z]?\d+$/.test(id)) {
    return (
      <a
        href={`https://meshb.nlm.nih.gov/record/view?ui=${id}`}
        target="_blank"
        rel="noreferrer"
        className="font-mono text-micro text-accent-text hover:underline"
      >
        {id}
      </a>
    );
  }
  if (scheme !== null && scheme.startsWith("openalex")) {
    // Bare ids get the scheme's own path: openalex.org/subfields/3309.
    const paths: Record<string, string> = {
      "openalex-topic": "topics",
      "openalex-subfield": "subfields",
      "openalex-field": "fields",
      "openalex-domain": "domains",
      "openalex-concept": "concepts",
    };
    const path = paths[scheme];
    if (path !== undefined) {
      const tail = id.split("/").pop() ?? id;
      return (
        <a
          href={`https://openalex.org/${path}/${tail}`}
          target="_blank"
          rel="noreferrer"
          className="font-mono text-micro text-accent-text hover:underline"
        >
          {tail}
        </a>
      );
    }
    return <IdentifierLink scheme="openalex" value={id.startsWith("openalex.org/") ? id.split("/").pop()! : id} />;
  }
  return <span className="font-mono text-micro text-muted">{id}</span>;
}

/** The first `limit` items; the rest go behind a "Show all N" disclosure. */
export function FirstN({
  items,
  limit = 10,
  wrap,
}: {
  items: ReactNode[];
  limit?: number;
  wrap: (children: ReactNode) => ReactNode;
}) {
  if (items.length <= limit) return <>{wrap(items)}</>;
  return (
    <div className="flex flex-col gap-1">
      {wrap(items.slice(0, limit))}
      <Disclosure summary={`Show all ${items.length}`}>{wrap(items.slice(limit))}</Disclosure>
    </div>
  );
}

/** Keywords as plain chips, one per free-text keyword. */
export function Keywords({ words }: { words: string[] }) {
  if (words.length === 0) return null;
  return (
    <FirstN
      items={words.map((word, index) => (
        <span key={`${word}:${index}`} className="rounded-[var(--radius-small)] bg-surface-muted px-1.5 py-0.5 text-label">
          {word}
        </span>
      ))}
      wrap={(children) => <span className="flex flex-wrap gap-1">{children}</span>}
    />
  );
}

/** Reference or citation rows: title, year, venue, DOI and other ids, sources. */
export function WorkRefList({ refs, emptyText }: { refs: WorkRefView[]; emptyText: string }) {
  const [limit, setLimit] = useState(20);
  if (refs.length === 0) return <p className="text-label text-muted">{emptyText}</p>;
  const shown = refs.slice(0, limit);
  return (
    <div className="flex flex-col gap-1.5">
      <ol className="flex flex-col gap-1.5">
        {shown.map((ref, index) => (
          <li key={`${ref.doi ?? ref.title ?? ref.raw ?? ""}:${index}`} className="flex flex-col gap-0.5 text-label">
            <span className="flex flex-wrap items-baseline gap-x-2">
              {ref.year !== null && <span className="tabular-nums text-muted">{ref.year}</span>}
              {ref.doi !== null ? (
                <ResolveLink scheme="doi" value={ref.doi}>
                  {ref.title ?? ref.doi}
                </ResolveLink>
              ) : (
                <span>{ref.title ?? ref.raw ?? "Untitled"}</span>
              )}
            </span>
            <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-micro text-muted">
              {ref.venue !== null && <span>{ref.venue}</span>}
              {ref.doi !== null && <IdentifierLink scheme="doi" value={ref.doi} />}
              {ref.ids.map((entry) => (
                <PidLink key={`${entry.scheme}:${entry.value}`} pid={`${entry.scheme}:${entry.value}`} />
              ))}
              {ref.sources.length > 0 && (
                <span>{ref.sources.map((source) => sourceInfo(source).title).join(", ")}</span>
              )}
            </span>
          </li>
        ))}
      </ol>
      {refs.length > limit && (
        <button type="button" onClick={() => setLimit(limit + 40)} className="self-start text-accent-text hover:underline">
          Show more of {refs.length - limit}
        </button>
      )}
    </div>
  );
}

/** Citation counts per year as small bars; the year label sits under each bar. */
export function CountsByYear({ counts }: { counts: { year: number; count: number }[] }) {
  if (counts.length === 0) return null;
  // A year with zero citations everywhere must not divide by zero.
  const max = Math.max(1, ...counts.map((entry) => entry.count));
  return (
    <div className="flex items-end gap-2 overflow-x-auto pb-1" role="img" aria-label="Citations per year, the highest reported count per year">
      {counts.map(({ year, count }) => (
        <div key={year} className="flex w-9 flex-none flex-col items-center gap-0.5">
          <span className="text-micro tabular-nums text-muted">{formatNumber(count)}</span>
          <div className="w-full rounded-t-[2px]" style={{ height: `${Math.max(2, (count / max) * 56)}px`, background: "var(--color-text-muted)" }} aria-hidden />
          <span className="text-micro tabular-nums text-muted">{year}</span>
        </div>
      ))}
    </div>
  );
}

/** A field name to its FieldView, for CompareBySource lookups. */
export function fieldsByName(view: EntityView): Map<string, FieldView> {
  return new Map(view.fields.map((field) => [field.name, field]));
}

/** A license as text: a URL license links to itself, SPDX text stays monospace. */
export function LicenseLine({ license }: { license: { raw: string; spdx: string | null; family?: string | null } }) {
  const text = license.spdx ?? license.family ?? license.raw;
  const href = safeHttpUrl(text);
  const body = href !== null ? (
    <a href={href} target="_blank" rel="noreferrer" className="break-all text-accent-text hover:underline">
      {text}
    </a>
  ) : (
    <span className="break-all font-mono">{text}</span>
  );
  return (
    <span className="flex flex-wrap items-baseline gap-x-2">
      {body}
      {license.spdx !== null && license.raw !== license.spdx && <span className="text-muted">as {license.raw}</span>}
    </span>
  );
}

/** A short label for a source list: "Crossref, OpenAlex". */
export function sourceNames(sources: string[]): string {
  return sources.map((source) => sourceInfo(source).title).join(", ");
}

/** Name variants as one line; long lists show the first 10 and disclosure the rest. */
export function NameList({ names }: { names: string[] }) {
  if (names.length <= 10) return <>{names.join("; ")}</>;
  return (
    <FirstN
      items={names.map((name, index) => <span key={`${name}:${index}`}>{name}</span>)}
      wrap={(children) => <span className="flex flex-wrap gap-x-2">{children}</span>}
    />
  );
}

/** Deduplicated web addresses as active links, with the sources that carry each. */
export function LinkList({ urls, field }: { urls: string[]; field: FieldView | undefined }) {
  const unique = [...new Set(urls)];
  if (unique.length === 0) return null;
  const carriers = (url: string): string[] => {
    if (field === undefined) return [];
    return Object.entries(field.values)
      .filter(([, value]) => asString(value) === url || asArray(value).some((entry) => asString(entry) === url))
      .map(([source]) => source);
  };
  return (
    <ul className="flex flex-col gap-1 text-label">
      {unique.map((url) => {
        const safe = safeHttpUrl(url);
        const sources = carriers(url);
        return (
          <li key={url} className="flex flex-wrap items-baseline gap-x-2">
            {safe !== null ? (
              <a href={safe} target="_blank" rel="noreferrer" className="break-all text-accent-text hover:underline">
                {url}
              </a>
            ) : (
              <span className="break-all font-mono text-label">{url}</span>
            )}
            {sources.length > 0 && <span className="text-micro text-muted">{sourceNames(sources)}</span>}
          </li>
        );
      })}
    </ul>
  );
}
