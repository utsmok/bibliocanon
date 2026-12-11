import { useMemo } from "react";
import type { CanonRunDetail } from "../../../api/types";
import { sortAgreement } from "../../../lib/canon";
import { humanize } from "../../../lib/format";
import { Disclosure } from "../../../components/Disclosure";
import { Table, TableWrap, Td, Th, Thead, Tr } from "../../../components/DataTable";
import { EmptyState } from "../../../components/EmptyState";

interface AgreementTabProps {
  run: CanonRunDetail;
}

/**
 * One row per compared field: a 100% stacked bar of agree, minor, and
 * conflict with a text equivalent, lowest agreement first. The row opens
 * the pairwise table.
 */
export function AgreementTab({ run }: AgreementTabProps) {
  const rows = useMemo(() => sortAgreement(run.agreement), [run.agreement]);

  if (rows.length === 0) {
    return <EmptyState message="No field was compared on more than one entity yet." />;
  }

  return (
    <div role="table" aria-label="Agreement per field" className="flex flex-col">
      <div role="row" className="grid grid-cols-[minmax(10rem,14rem)_1fr_auto] items-center gap-3 border-b border-border pb-1 text-label font-medium text-muted">
        <span role="columnheader">Field</span>
        <span role="columnheader">Compared values</span>
        <span role="columnheader">Agree</span>
      </div>
      {rows.map((row) => {
        const total = row.compared;
        const pct = (count: number) => (total === 0 ? 0 : (count / total) * 100);
        return (
          <Disclosure
            key={row.field}
            summary={
              <span className="grid flex-1 grid-cols-[minmax(10rem,14rem)_1fr_auto] items-center gap-3 pr-2 text-label">
                <span className="truncate font-normal">{humanize(row.field)}</span>
                <span
                  role="img"
                  aria-label={`${row.agreed} of ${row.compared} agree, ${row.minor} minor, ${row.conflict} conflict`}
                  className="flex h-3 w-full max-w-96 overflow-hidden rounded-[2px] bg-surface-muted"
                >
                  <span aria-hidden className="bg-agree" style={{ width: `${pct(row.agreed)}%` }} />
                  <span aria-hidden className="bg-minor" style={{ width: `${pct(row.minor)}%` }} />
                  <span aria-hidden className="bg-conflict" style={{ width: `${pct(row.conflict)}%` }} />
                </span>
                <span className="tabular-nums text-muted">
                  {row.agreed} of {row.compared} agree
                </span>
              </span>
            }
          >
            <div className="pb-2">
              <PairTable field={row.field} pairs={row.pairs} />
            </div>
          </Disclosure>
        );
      })}
    </div>
  );
}

function PairTable({ field, pairs }: { field: string; pairs: CanonRunDetail["agreement"][number]["pairs"] }) {
  if (pairs.length === 0) {
    return <p className="text-label text-muted">No pairwise comparison for this field.</p>;
  }
  const pct = (count: number, total: number) =>
    total === 0 ? "0%" : `${Math.round((count / total) * 100)}% (${count})`;
  return (
    <TableWrap label={`Pairwise agreement on ${humanize(field)}`}>
      <Table dense>
        <Thead>
          <tr>
            <Th>Left</Th>
            <Th>Right</Th>
            <Th className="text-right">Compared</Th>
            <Th className="text-right">Agreed</Th>
            <Th className="text-right">Minor</Th>
            <Th className="text-right">Conflict</Th>
          </tr>
        </Thead>
        <tbody>
          {pairs.map((pair) => (
            <Tr key={`${pair.left}:${pair.right}`}>
              <Td>{pair.left}</Td>
              <Td>{pair.right}</Td>
              <Td className="text-right tabular-nums">{pair.compared}</Td>
              <Td className="text-right tabular-nums">{pct(pair.agreed, pair.compared)}</Td>
              <Td className={`text-right tabular-nums ${pair.minor > 0 ? "text-minor" : "text-muted"}`}>{pct(pair.minor, pair.compared)}</Td>
              <Td className={`text-right tabular-nums ${pair.conflicted > 0 ? "text-conflict" : "text-muted"}`}>{pct(pair.conflicted, pair.compared)}</Td>
            </Tr>
          ))}
        </tbody>
      </Table>
    </TableWrap>
  );
}
