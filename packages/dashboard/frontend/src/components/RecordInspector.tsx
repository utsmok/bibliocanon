import { useState } from "react";
import { useCanonRecord } from "../api/hooks";
import { ErrorState } from "./ErrorState";
import { FieldList } from "./FieldValue";
import { InspectorPanel } from "./InspectorPanel";
import { JsonView } from "./JsonView";
import { ProvenanceLine } from "./ProvenanceLine";
import { Skeleton } from "./Skeleton";
import { TabGroup, TabPanel, Tabs } from "./Tabs";
import { PidLink } from "./IdentifierLink";
import { sourceInfo } from "../lib/sources";

interface RecordInspectorProps {
  onClose: () => void;
  source: string;
  kind: string;
  recordId: string;
  /** All stored record IDs from this source; shows a switcher when more than one exists. */
  recordIds?: string[];
  /** Switches the active record ID inside the open inspector panel. */
  onSelectRecord?: (recordId: string) => void;
  /** The source's documentation page, shown by the provenance line. */
  docsUrl?: string;
}

/** Record switcher rendered inside RecordInspector when a source has multiple records. */
export function RecordSwitcher({
  source,
  recordId,
  recordIds,
  onSelectRecord,
}: {
  source: string;
  recordId: string;
  recordIds: string[];
  onSelectRecord: (recordId: string) => void;
}) {
  if (recordIds.length <= 1) return null;
  return (
    <nav aria-label={`Records from ${sourceInfo(source).title}`} className="flex flex-wrap items-center gap-1.5">
      <span className="text-micro text-muted">Record:</span>
      {recordIds.map((id, index) => {
        const selected = id === recordId;
        return (
          <button
            key={id}
            type="button"
            aria-pressed={selected}
            onClick={() => onSelectRecord(id)}
            className={`cursor-pointer rounded-[var(--radius-small)] border px-2 py-0.5 font-mono text-micro ${
              selected
                ? "border-accent bg-accent/10 font-medium text-accent-text"
                : "border-border bg-surface text-muted hover:bg-surface-muted hover:text-text"
            }`}
          >
            {index + 1} · {id}
          </button>
        );
      })}
    </nav>
  );
}

/**
 * One stored source record in the inspector panel: the provenance line
 * (fetched date, response URL and status, raw response), then the facts,
 * the stored model JSON, and the record's links. The parent mounts it only
 * while a record is open.
 */
export function RecordInspector({
  onClose,
  source,
  kind,
  recordId,
  recordIds,
  onSelectRecord,
  docsUrl,
}: RecordInspectorProps) {
  const [tab, setTab] = useState("facts");
  const record = useCanonRecord(source, kind, recordId);
  const title = `${sourceInfo(source).title} ${recordId}`;

  return (
    <InspectorPanel open onClose={onClose} title={title}>
      <div className="flex flex-col gap-3">
        {recordIds !== undefined && recordIds.length > 1 && onSelectRecord !== undefined && (
          <RecordSwitcher
            source={source}
            recordId={recordId}
            recordIds={recordIds}
            onSelectRecord={onSelectRecord}
          />
        )}
        {record.isPending ? (
          <div className="flex flex-col gap-2">
            <Skeleton className="h-4 w-72" />
            <Skeleton className="h-40 w-full" />
          </div>
        ) : record.isError ? (
          <ErrorState problem="The record could not be loaded" error={record.error} onRetry={() => void record.refetch()} />
        ) : record.data === undefined ? null : (
          <>
            <ProvenanceLine
              source={record.data.source}
              docsUrl={docsUrl}
              call={record.data.record_id}
              fetchedAt={record.data.fetched_at}
              http={record.data.response === null ? [] : [record.data.response]}
            />
            <TabGroup>
              <Tabs
                label="Record views"
                value={tab}
                onChange={setTab}
                tabs={[
                  { id: "facts", label: "Facts" },
                  { id: "record", label: "Source record" },
                  { id: "links", label: "Links" },
                ]}
              />
              <TabPanel id="facts" active={tab === "facts"}>
                <FieldList data={record.data.facts} hideEmpty />
              </TabPanel>
              <TabPanel id="record" active={tab === "record"}>
                {/* The API serializes an absent payload as JSON null. */}
                {record.data.payload == null ? (
                  <p className="text-label text-muted">
                    This record has no stored model JSON; the facts above are all the dashboard keeps.
                  </p>
                ) : (
                  <JsonView value={record.data.payload} />
                )}
              </TabPanel>
              <TabPanel id="links" active={tab === "links"}>
                <LinkTable links={record.data.links} />
              </TabPanel>
            </TabGroup>
          </>
        )}
      </div>
    </InspectorPanel>
  );
}

function LinkTable({ links }: { links: Record<string, unknown>[] }) {
  if (links.length === 0) {
    return <p className="text-label text-muted">This record lists no links.</p>;
  }
  return (
    <table className="w-full border-collapse text-label">
      <thead>
        <tr className="border-b border-border text-left text-muted">
          <th className="px-1 py-1 font-medium">Relation</th>
          <th className="px-1 py-1 font-medium">Target</th>
        </tr>
      </thead>
      <tbody>
        {links.map((link, index) => {
          const pid =
            typeof link.pid === "object" && link.pid !== null
              ? (link.pid as Record<string, unknown>)
              : null;
          const pidText =
            pid !== null && typeof pid.scheme === "string" && typeof pid.value === "string"
              ? `${pid.scheme}:${pid.value}`
              : "";
          // The source's own name for the relation ("has-preprint"); the
          // LinkKind is the fallback when the source does not name one.
          const relation =
            typeof link.relation === "string" && link.relation !== ""
              ? link.relation
              : typeof link.kind === "string"
                ? link.kind
                : "";
          return (
            <tr key={index} className="border-b border-border last:border-b-0">
              <td className="px-1 py-1.5">{relation}</td>
              <td className="px-1 py-1.5 font-mono">
                {pidText !== "" ? <PidLink pid={pidText} /> : ""}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
