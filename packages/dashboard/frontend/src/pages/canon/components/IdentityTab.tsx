import { useMemo } from "react";
import type { EntityView } from "../../../api/types";
import { sourceInfo } from "../../../lib/sources";
import { humanize } from "../../../lib/format";
import { IdentifierLink } from "../../../components/IdentifierLink";
import { Table, TableWrap, Td, Th, Thead, Tr } from "../../../components/DataTable";
import { EmptyState } from "../../../components/EmptyState";

interface IdentityTabProps {
  entity: EntityView;
  /** Opens the record inspector for one source record (from the graph nodes). */
  onOpenRecord?: (source: string, recordId: string) => void;
}

/**
 * Why these records were treated as one entity: the join graph (records in
 * a circle, edges labelled with the shared identifier), the edge table,
 * the identity conflicts and possible duplicates, and the entity's links.
 * Past 30 nodes the graph is replaced by the edge table alone.
 */
export function IdentityTab({ entity, onOpenRecord }: IdentityTabProps) {
  const nodes = useMemo(
    () =>
      entity.sources.flatMap((view) =>
        view.record_ids.map((recordId) => ({ source: view.source, recordId })),
      ),
    [entity.sources],
  );
  const showGraph = nodes.length <= 30 && entity.joins.length <= nodes.length * 3;

  return (
    <div className="flex flex-col gap-6">
      {showGraph ? (
        <JoinGraph entity={entity} nodes={nodes} onOpenRecord={onOpenRecord} />
      ) : (
        <p className="text-label text-muted">
          {nodes.length} records are part of this entity; the graph is too large to draw, so the edges are listed below.
        </p>
      )}

      <section className="flex flex-col gap-1">
        <h3 className="text-title font-semibold">Join edges</h3>
        {entity.joins.length === 0 ? (
          <p className="text-label text-muted">No pair of records shares an identifier.</p>
        ) : (
          <TableWrap label="Records joined by a shared identifier">
            <Table dense>
              <Thead>
                <tr>
                  <Th>Left record</Th>
                  <Th>Right record</Th>
                  <Th>Shared identifier</Th>
                </tr>
              </Thead>
              <tbody>
                {entity.joins.map((edge, index) => (
                  <Tr key={index}>
                    <Td className="font-mono text-label">{edge.left}</Td>
                    <Td className="font-mono text-label">{edge.right}</Td>
                    <Td>{<Pid pid={edge.pid} />}</Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
          </TableWrap>
        )}
      </section>

      {entity.identity_conflicts.length > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="text-title font-semibold">Identity conflicts</h3>
          <ul className="flex flex-col gap-1 text-label">
            {entity.identity_conflicts.map((conflict, index) => {
              const scheme = typeof conflict.scheme === "string" ? conflict.scheme : "identifier";
              const values = Array.isArray(conflict.values) ? conflict.values.map(String).join(", ") : "";
              return (
                <li key={index}>
                  Records of this entity carry different {scheme} values ({values}); they were not merged.
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {entity.possible_duplicates.length > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="text-title font-semibold">Possible duplicates</h3>
          <ul className="flex flex-col gap-1 text-label">
            {entity.possible_duplicates.map((duplicate, index) => (
              <li key={index}>
                Another cluster may name the same entity ({String(duplicate.canonical_id ?? "")}); the match rule was{" "}
                {String(duplicate.rule ?? "")}.
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="flex flex-col gap-1">
        <h3 className="text-title font-semibold">Links</h3>
        {entity.links.length === 0 ? (
          <p className="text-label text-muted">This entity lists no links.</p>
        ) : (
          <TableWrap label="Typed links of this entity">
            <Table dense>
              <Thead>
                <tr>
                  <Th>Relation</Th>
                  <Th>Target</Th>
                  <Th>Sources</Th>
                </tr>
              </Thead>
              <tbody>
                {entity.links.map((link, index) => {
                  const relations = Array.isArray(link.relations) ? link.relations.filter((r): r is string => typeof r === "string") : [];
                  const relationText = [typeof link.kind === "string" ? link.kind : "", ...relations]
                    .filter((part) => part !== "")
                    .map((part) => humanize(part))
                    .join(", ");
                  const pidRecord = typeof link.pid === "object" && link.pid !== null ? (link.pid as Record<string, unknown>) : null;
                  const pidText = pidRecord !== null ? `${String(pidRecord.scheme ?? "")}:${String(pidRecord.value ?? "")}` : "";
                  return (
                    <Tr key={index}>
                      <Td>{relationText}</Td>
                      <Td>{<Pid pid={pidText} />}</Td>
                      <Td className="text-muted">
                        {Array.isArray(link.sources) ? link.sources.map((s) => sourceInfo(String(s)).title).join(", ") : ""}
                      </Td>
                    </Tr>
                  );
                })}
              </tbody>
            </Table>
          </TableWrap>
        )}
      </section>
    </div>
  );
}

interface GraphNode {
  source: string;
  recordId: string;
}

const GRAPH_SIZE = 440;

function JoinGraph({ entity, nodes, onOpenRecord }: { entity: EntityView; nodes: GraphNode[]; onOpenRecord?: (source: string, recordId: string) => void }) {
  if (nodes.length === 0) {
    return <EmptyState message="No source record is stored for this entity." />;
  }
  const center = GRAPH_SIZE / 2;
  const radius = center - 70;
  // Group by source: consecutive angular slices per source.
  const positions = nodes.map((node, index) => {
    const angle = (2 * Math.PI * index) / nodes.length - Math.PI / 2;
    return { ...node, x: center + radius * Math.cos(angle), y: center + radius * Math.sin(angle) };
  });
  const keyOf = (ref: string) => ref;
  const find = (ref: string) => positions.find((node) => `${node.source}:${node.recordId}` === ref);
  const queryEdges = entity.query !== null;

  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-title font-semibold">Join graph</h3>
      <svg
        role="img"
        aria-label={`Join graph of ${nodes.length} records with ${entity.joins.length} edges`}
        viewBox={`0 0 ${GRAPH_SIZE} ${GRAPH_SIZE}`}
        className="mx-auto max-w-xl"
      >
        {entity.joins.map((edge, index) => {
          const left = find(edge.left);
          const right = find(edge.right);
          if (left === undefined || right === undefined) return null;
          const fromQuery = queryEdges && edge.pid === entity.query;
          return (
            <line
              key={index}
              x1={left.x}
              y1={left.y}
              x2={right.x}
              y2={right.y}
              stroke={fromQuery ? "var(--signal-orange)" : "var(--color-border)"}
              strokeWidth={fromQuery ? 2 : 1}
            >
              <title>{edge.pid}</title>
            </line>
          );
        })}
        {positions.map((node) => {
          const info = sourceInfo(node.source);
          const label = `${info.code} ${node.recordId}`;
          // Size each box to its label so long record ids never overflow it.
          const width = Math.min(200, Math.max(64, label.length * 5.6 + 14));
          const open = () => onOpenRecord?.(node.source, node.recordId);
          return (
            <g
              key={keyOf(`${node.source}:${node.recordId}`)}
              data-source={node.source}
              role="button"
              tabIndex={0}
              aria-label={`${info.title} record ${node.recordId}`}
              onClick={open}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  open();
                }
              }}
              className={onOpenRecord !== undefined ? "cursor-pointer" : undefined}
            >
              <rect
                x={node.x - width / 2}
                y={node.y - 11}
                width={width}
                height={22}
                rx={4}
                fill="var(--color-surface)"
                stroke="var(--color-border)"
              />
              <text x={node.x} y={node.y + 3.5} textAnchor="middle" fontSize="9" fill="var(--color-text)" fontFamily="ui-monospace, monospace">
                {label.length > 34 ? `${label.slice(0, 33)}…` : label}
              </text>
            </g>
          );
        })}
      </svg>
      {onOpenRecord !== undefined && (
        <p className="text-micro text-muted">Select a record to inspect it.</p>
      )}
    </section>
  );
}

/** A `scheme:value` pid as an identifier link; plain text when unknown. */
function Pid({ pid }: { pid: string }) {
  const colon = pid.indexOf(":");
  if (colon === -1) return <span className="font-mono text-label">{pid}</span>;
  return <IdentifierLink scheme={pid.slice(0, colon)} value={pid.slice(colon + 1)} />;
}

