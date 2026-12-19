import { useState } from "react";
import { RecordInspector } from "../../../components/RecordInspector";

export interface OpenRecord {
  source: string;
  kind: string;
  recordId: string;
  /** All stored record IDs from this source, enabling a switcher when multiple exist. */
  recordIds?: string[];
}

/**
 * State and panel for the record inspector, shared by the run and entity
 * pages: `openRecord` from any Record link or source chip, Escape closes.
 */
export function useRecordInspector() {
  const [record, setRecord] = useState<OpenRecord | null>(null);
  const panel = record === null ? null : (
    <RecordInspector
      key={`${record.source}:${record.kind}`}
      onClose={() => setRecord(null)}
      source={record.source}
      kind={record.kind}
      recordId={record.recordId}
      recordIds={record.recordIds}
      onSelectRecord={(nextId) => setRecord((current) => (current === null ? null : { ...current, recordId: nextId }))}
    />
  );
  return { openRecord: setRecord, panel };
}

export type OpenRecordSetter = (record: OpenRecord) => void;
