import { useState } from "react";
import { RecordInspector } from "../../../components/RecordInspector";

export interface OpenRecord {
  source: string;
  kind: string;
  recordId: string;
}

/**
 * State and panel for the record inspector, shared by the run and entity
 * pages: `openRecord` from any Record link or source chip, Escape closes.
 */
export function useRecordInspector() {
  const [record, setRecord] = useState<OpenRecord | null>(null);
  const panel = record === null ? null : (
    <RecordInspector
      key={`${record.source}:${record.recordId}`}
      onClose={() => setRecord(null)}
      source={record.source}
      kind={record.kind}
      recordId={record.recordId}
    />
  );
  return { openRecord: setRecord, panel };
}

export type OpenRecordSetter = (record: OpenRecord) => void;
