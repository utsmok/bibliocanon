import { useMemo, useState } from "react";
import { Link } from "react-router";
import { TriangleAlert } from "lucide-react";
import type { EntityRow } from "../../../api/types";
import {
  filterEntityRows,
  sortEntityRows,
} from "../../../lib/canon";
import { AgreementStrip } from "../../../components/SourceMark";
import { IdentifierLink } from "../../../components/IdentifierLink";
import { Input } from "../../../components/Input";
import { Table, TableWrap, Td, Th, Thead, Tr, type SortState } from "../../../components/DataTable";
import { VirtualRows } from "../../../components/VirtualRows";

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

  if (rows.length > 100) {
    return (
      <div className="flex flex-col gap-2">
        <SearchBox value={search} onChange={setSearch} />
        <div className={`grid border-b border-border px-2.5 py-1 text-label font-medium text-muted ${GRID}`}>
          <span>Label</span>
          <span>Canonical id</span>
          <span>Sources</span>
          <span className="text-right">Conflicts</span>
          <span className="text-right">Minor</span>
          <span className="text-right">Failures</span>
        </div>
        <VirtualRows
          items={rows}
          estimateSize={40}
          className="max-h-[28rem] rounded-[var(--radius-base)] border border-border bg-surface"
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

/** A `urn:biblio:work:doi:...` canonical id; the last two segments link. */
function CanonicalIdLink({ id }: { id: string }) {
  const parts = id.split(":");
  const scheme = parts.length >= 2 ? parts[parts.length - 2]! : id;
  const value = parts[parts.length - 1]!;
  return <IdentifierLink scheme={scheme} value={value} />;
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
    <div className={`${GRID} border-b border-border px-2.5 py-1.5 text-label`}>
      <Link to={`/canon/runs/${runId}/${row.index}`} className="truncate font-medium text-accent-text hover:underline">
        {row.label}
      </Link>
      <span className="truncate font-mono text-label">{row.canonical_id ?? "None"}</span>
      <AgreementStrip
        animate={animate}
        labels={labels}
        entries={runSources.map((source) => ({
          source,
          state: row.sources.includes(source) ? ("agree" as const) : ("absent" as const),
        }))}
      />
      <span className={`text-right ${row.conflicts > 0 ? "text-conflict" : "text-muted"}`}>{row.conflicts}</span>
      <span className="text-right">{row.minor}</span>
      <span className="text-right">{row.failures}</span>
    </div>
  );
}
