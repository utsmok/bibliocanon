import { useMemo, useState } from "react";
import { Link } from "react-router";
import { ArrowDown, ArrowUp, ArrowUpDown, TriangleAlert } from "lucide-react";
import type { EntityRow } from "../../../api/types";
import {
  filterEntityRows,
  sortEntityRows,
} from "../../../lib/canon";
import { AgreementStrip } from "../../../components/SourceMark";
import { IdentifierLink } from "../../../components/IdentifierLink";
import { Input } from "../../../components/Input";
import { Table, TableWrap, Td, Th, Thead, Tr, type SortState } from "../../../components/DataTable";
import { EmptyState } from "../../../components/EmptyState";
import { VirtualRows } from "../../../components/VirtualRows";
import { parseCanonicalId } from "../links";

/** Column set shared by the table header labels and the grid header. */
const GRID_COLUMNS = [
  { key: "label", label: "Label", align: "left" },
  { key: "canonical_id", label: "Canonical id", align: "left" },
  { key: "sources", label: "Sources", align: "left" },
  { key: "conflicts", label: "Conflicts", align: "right" },
  { key: "minor", label: "Minor", align: "right" },
  { key: "failures", label: "Failures", align: "right" },
] as const;

const GRID = "grid grid-cols-[minmax(12rem,1fr)_minmax(10rem,13rem)_11rem_6rem_5rem_5rem] items-center gap-2";

interface EntitiesTabProps {
  runId: number | string;
  entities: EntityRow[];
  runSources: string[];
  /** Stagger the source marks; true right after the job finished. */
  animate?: boolean;
}

/** The run's entity list: sortable, filterable, virtualized past 100 rows. */
export function EntitiesTab({ runId, entities, runSources, animate = false }: EntitiesTabProps) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState>({ key: "conflicts", dir: "desc" });
  const onSortChange = (key: string) =>
    setSort((previous) =>
      previous.key === key
        ? { key, dir: previous.dir === "asc" ? "desc" : "asc" }
        : { key, dir: key === "conflicts" ? "desc" : "asc" },
    );

  const rows = useMemo(() => {
    const filtered = filterEntityRows(entities, search);
    return sortEntityRows(filtered, sort.key as Parameters<typeof sortEntityRows>[1], sort.dir);
  }, [entities, search, sort]);

  const header = (
    <Thead>
      <tr>
        <Th sortKey="label" sort={sort} onSortChange={onSortChange}>Label</Th>
        <Th sortKey="canonical_id" sort={sort} onSortChange={onSortChange}>Canonical id</Th>
        <Th sortKey="sources" sort={sort} onSortChange={onSortChange}>Sources</Th>
        <Th sortKey="conflicts" sort={sort} onSortChange={onSortChange} className="text-right">Conflicts</Th>
        <Th sortKey="minor" sort={sort} onSortChange={onSortChange} className="text-right">Minor</Th>
        <Th sortKey="failures" sort={sort} onSortChange={onSortChange} className="text-right">Failures</Th>
      </tr>
    </Thead>
  );

  const answeredLabels = (row: EntityRow) =>
    Object.fromEntries(
      runSources.map((source) => [source, row.sources.includes(source) ? "answered for this entity" : "No answer"]),
    );

  if (rows.length === 0) {
    return (
      <div className="flex flex-col gap-2">
        <SearchBox value={search} onChange={setSearch} />
        <EmptyState message="No entity matches this filter." action={{ label: "Clear the filter", onClick: () => setSearch("") }} />
      </div>
    );
  }

  if (rows.length > 100) {
    return (
      <div className="flex flex-col gap-2">
        <SearchBox value={search} onChange={setSearch} />
        <TableWrap label="Entities of this run">
          {/* The virtualized branch keeps every feature of the table branch:
              sortable headers, id links, and the conflict mark. */}
          <div role="table" aria-label="Entities of this run" className="min-w-[52rem]">
            <div role="row" className={`grid border-b border-border px-2.5 py-1 text-label font-medium text-muted ${GRID}`}>
              {GRID_COLUMNS.map((column) => (
                <span
                  key={column.key}
                  role="columnheader"
                  aria-sort={sort.key === column.key ? (sort.dir === "desc" ? "descending" : "ascending") : undefined}
                  className={column.align === "right" ? "text-right" : ""}
                >
                  <button
                    type="button"
                    onClick={() => onSortChange(column.key)}
                    className="inline-flex cursor-pointer items-center gap-1 hover:text-text focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
                  >
                    {column.label}
                    {(() => {
                      const active = sort.key === column.key;
                      const Icon = active ? (sort.dir === "desc" ? ArrowDown : ArrowUp) : ArrowUpDown;
                      return <Icon size={13} className={active ? "text-accent-text" : "text-muted"} aria-hidden />;
                    })()}
                  </button>
                </span>
              ))}
            </div>
            <VirtualRows
              items={rows}
              estimateSize={40}
              className="max-h-[28rem] bg-surface"
              renderItem={(row) => (
                <EntityGridRow
                  row={row}
                  runId={runId}
                  runSources={runSources}
                  labels={answeredLabels(row)}
                  animate={animate}
                />
              )}
            />
          </div>
        </TableWrap>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <SearchBox value={search} onChange={setSearch} />
      <TableWrap label="Entities of this run">
        <Table>
          {header}
          <tbody>
            {rows.map((row) => (
              <Tr key={row.index}>
                <Td>
                  <Link to={`/canon/runs/${runId}/${row.index}`} className="font-medium text-accent-text hover:underline">
                    {row.label}
                  </Link>
                  {row.query !== null && <span className="sr-only">{`, asked with ${row.query}`}</span>}
                </Td>
                <Td>
                  {row.canonical_id === null ? (
                    <span className="text-muted">None</span>
                  ) : (
                    <CanonicalIdLink id={row.canonical_id} />
                  )}
                </Td>
                <Td>
                  <AgreementStrip
                    animate={animate}
                    labels={answeredLabels(row)}
                    entries={runSources.map((source) => ({
                      source,
                      state: row.sources.includes(source) ? ("agree" as const) : ("absent" as const),
                    }))}
                  />
                </Td>
                <Td className="text-right">
                  {row.conflicts > 0 ? (
                    <span className="inline-flex items-center justify-end gap-1 text-conflict">
                      <TriangleAlert size={12} aria-hidden />
                      {row.conflicts}
                    </span>
                  ) : (
                    <span className="text-muted">None</span>
                  )}
                </Td>
                <Td className="text-right">{row.minor > 0 ? row.minor : <span className="text-muted">None</span>}</Td>
                <Td className="text-right">{row.failures > 0 ? row.failures : <span className="text-muted">None</span>}</Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      </TableWrap>
    </div>
  );
}

function SearchBox({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <Input
      type="search"
      value={value}
      onChange={(event) => onChange(event.target.value)}
      placeholder="Filter by label or identifier"
      aria-label="Filter entities"
      className="max-w-sm"
    />
  );
}

/** A `urn:biblio:<kind>:<scheme>:<value>` canonical id; scheme and value link. */
function CanonicalIdLink({ id }: { id: string }) {
  const parsed = parseCanonicalId(id);
  if (parsed === null) return <span className="break-all font-mono text-label">{id}</span>;
  return <IdentifierLink scheme={parsed.scheme} value={parsed.value} />;
}

function EntityGridRow({
  row,
  runId,
  runSources,
  labels,
  animate,
}: {
  row: EntityRow;
  runId: number | string;
  runSources: string[];
  labels: Record<string, string>;
  animate: boolean;
}) {
  return (
    <div role="row" className={`${GRID} border-b border-border px-2.5 py-1.5 text-label`}>
      <span role="cell">
        <Link to={`/canon/runs/${runId}/${row.index}`} className="font-medium text-accent-text hover:underline">
          {row.label}
        </Link>
        {row.query !== null && <span className="sr-only">{`, asked with ${row.query}`}</span>}
      </span>
      <span role="cell" className="truncate font-mono text-label">
        {row.canonical_id === null ? "None" : <CanonicalIdLink id={row.canonical_id} />}
      </span>
      <span role="cell">
        <AgreementStrip
          animate={animate}
          labels={labels}
          entries={runSources.map((source) => ({
            source,
            state: row.sources.includes(source) ? ("agree" as const) : ("absent" as const),
          }))}
        />
      </span>
      <span role="cell" className="text-right">
        {row.conflicts > 0 ? (
          <span className="inline-flex items-center justify-end gap-1 text-conflict">
            <TriangleAlert size={12} aria-hidden />
            {row.conflicts}
          </span>
        ) : (
          <span className="text-muted">0</span>
        )}
      </span>
      <span role="cell" className="text-right tabular-nums">{row.minor}</span>
      <span role="cell" className="text-right tabular-nums">{row.failures}</span>
    </div>
  );
}
