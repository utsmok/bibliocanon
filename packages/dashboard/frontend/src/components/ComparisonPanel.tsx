import type { FieldView, SourceView } from "../api/types";
import { markState } from "../lib/canon";
import { humanize } from "../lib/format";
import { safeUrl } from "../lib/safeUrl";
import { sourceInfo } from "../lib/sources";
import { Button } from "./Button";
import { FieldValue } from "./FieldValue";
import { SourceMark, type SourceState } from "./SourceMark";
import { UnionMatrix } from "./UnionMatrix";

const STATE_WORDS: Record<SourceState, string> = {
  chosen: "Chosen",
  agree: "Agrees",
  minor: "Differs, minor",
  conflict: "Differs",
  silent: "No value",
  absent: "No record",
};

interface ComparisonPanelProps {
  field: FieldView;
  /** The entity's sources: fetched dates, response ids, record ids. */
  sources: SourceView[];
  /** Strip order of the page; the matrix and collapsed lines follow it. */
  order: string[];
  /** Entity kind, used to fetch the record behind a source's value. */
  kind: string;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
  /** Jump to another field row ("Chosen together with Venue"). */
  onOpenField?: (name: string) => void;
  /** Pins `field` to `source`'s value; absent when the page disables pinning. */
  onPin?: (field: string, source: string) => void;
  /** Removes the field's pin; absent when the page disables pinning. */
  onUnpin?: (field: string, pinId: number) => void;
  /** Cardinality warnings that keep unused records out of the comparison. */
  recordLimits?: Map<string, number>;
}

/**
 * The open state of a field row: the rule that chose the value, then one
 * row per source with its own value, state, fetch date, and the links to
 * the record, the raw response, and the place to report a fix. Union
 * fields show the merge matrix instead of per-source rows.
 */
export function ComparisonPanel({
  field,
  sources,
  order,
  kind,
  onOpenRecord,
  onOpenField,
  onPin,
  onUnpin,
  recordLimits,
}: ComparisonPanelProps) {
  const bySource = new Map(sources.map((view) => [view.source, view]));
  const valueSources = Object.keys(field.values);
  const ruleOrder = field.rule.order.filter((source) => valueSources.includes(source));
  const restOrder = valueSources.filter((source) => !ruleOrder.includes(source));
  const absent = order.filter(
    (source) => !valueSources.includes(source) && !field.silent.includes(source),
  );

  return (
    <div className="flex flex-col gap-2 pt-1 pb-2">
      <div className="flex flex-col gap-0.5 text-label">
        <p>{field.rule.description}</p>
        <p className="flex flex-wrap items-center gap-1 text-muted">
          <span>Order:</span>
          {field.rule.order.map((source, index) => (
            <span key={source} className="inline-flex items-center gap-1">
              {index > 0 && <span aria-hidden>&gt;</span>}
              <span
                data-source={source}
                className="font-mono text-micro font-semibold"
                title={sourceInfo(source).title}
              >
                {sourceInfo(source).code}
              </span>
            </span>
          ))}
        </p>
        {field.rule.comparator_doc !== null && <p className="text-muted">{field.rule.comparator_doc}</p>}
        {field.rule.follows !== null && onOpenField !== undefined && (
          <p>
            Chosen together with{" "}
            <button type="button" className="text-accent-text hover:underline" onClick={() => onOpenField(field.rule.follows!)}>
              {humanize(field.rule.follows)}
            </button>
          </p>
        )}
      </div>

      {field.items.length > 0 ? (
        <UnionMatrix items={field.items} sources={order} label={`Sources that listed each ${humanize(field.name)} item`} />
      ) : (
        <div className="flex flex-col">
          {field.pinned === true && (
            <div className="flex flex-wrap items-center gap-2 py-1.5 text-label">
              <span className="rounded-[var(--radius-pill)] border border-accent px-2 py-0.5 font-medium text-accent-text">
                Pinned
              </span>
              {onUnpin !== undefined && field.pin_id != null && (
                <Button variant="ghost" size="sm" onClick={() => onUnpin(field.name, field.pin_id!)}>
                  Remove pin
                </Button>
              )}
            </div>
          )}
          <div role="table" aria-label={`Sources of ${field.label}`} className="flex flex-col">
            {[...ruleOrder, ...restOrder].map((source) => (
              <SourceRow
                key={source}
                source={source}
                field={field}
                kind={kind}
                view={bySource.get(source)}
                onOpenRecord={onOpenRecord}
                onPin={onPin}
                recordLimit={recordLimits?.get(source)}
              />
            ))}
            {field.silent.map((source) => (
              <SourceRow
                key={source}
                source={source}
                field={field}
                kind={kind}
                view={bySource.get(source)}
                onOpenRecord={onOpenRecord}
                onPin={onPin}
                recordLimit={recordLimits?.get(source)}
              />
            ))}
          </div>
          {absent.length > 0 && (
            <div className="flex flex-wrap items-center gap-1 border-b border-border py-1.5 text-label text-muted">
              No record from:
              {absent.map((source) => (
                <span key={source} data-source={source} className="inline-flex items-center gap-1">
                  <SourceMark source={source} state="absent" />
                  <span className="sr-only">{sourceInfo(source).title}</span>
                  {sourceInfo(source).title}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function SourceRow({
  source,
  field,
  kind,
  view,
  onOpenRecord,
  onPin,
  recordLimit,
}: {
  source: string;
  field: FieldView;
  kind: string;
  view: SourceView | undefined;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
  onPin?: (field: string, source: string) => void;
  /** Total records the source returned; 1 button renders plus a count of the unused rest. */
  recordLimit?: number;
}) {
  const state = markState(field, source);
  const info = sourceInfo(source);
  const recordIds = view?.record_ids ?? [];
  const shownRecords = recordLimit !== undefined ? recordIds.slice(0, 1) : recordIds;
  const unusedRecords = recordLimit !== undefined ? Math.max(0, recordLimit - 1) : 0;
  const fix = field.fix_at[source];
  const fixHref = fix !== undefined && fix.url !== undefined && fix.url !== null ? safeUrl(fix.url) : null;
  const fetched = view?.fetched_at;
  const hasValue = field.values[source] !== undefined;
  return (
    <div
      role="row"
      data-source={source}
      className="grid grid-cols-[1.5rem_9rem_minmax(14rem,1fr)_7rem_6rem_3.5rem_auto] items-start gap-2 border-b border-border py-1.5 text-label"
    >
      <span role="cell" className="pt-0.5">
        <SourceMark source={source} state={state} />
      </span>
      <span role="cell" className="font-medium">{info.title}</span>
      <span role="cell" className="flex min-w-0 flex-col gap-0.5">
        <FieldValue value={field.values[source]} name={field.name} />
        {fixHref !== null && (
          <a href={fixHref} target="_blank" rel="noreferrer" className="text-micro text-accent-text hover:underline">
            Report at {fix?.who}
          </a>
        )}
        {fix !== undefined && fixHref === null && (
          <span className="text-micro text-muted">Report at {fix.who}</span>
        )}
      </span>
      <span role="cell" className={state === "minor" ? "text-minor" : state === "conflict" ? "text-conflict" : state === "chosen" ? "text-accent-text" : "text-muted"}>
        {STATE_WORDS[state]}
      </span>
      <span role="cell" className="flex flex-col text-muted">
        {fetched !== undefined && fetched !== null && <span>{new Date(fetched).toLocaleDateString("en-GB")}</span>}
        {view?.response_id !== undefined && view?.response_id !== null && (
          <a href={`/api/canon/responses/${view.response_id}`} download className="text-accent-text hover:underline">
            Response
          </a>
        )}
      </span>
      <span role="cell" className="flex flex-col items-end">
        {shownRecords.map((recordId, index) => (
          <button
            key={recordId}
            type="button"
            className="cursor-pointer text-accent-text hover:underline"
            onClick={() => onOpenRecord(source, recordId, kind)}
          >
            {recordIds.length > 1 ? `Record ${index + 1}` : "Record"}
          </button>
        ))}
        {unusedRecords > 0 && <span className="text-micro text-muted">{unusedRecords} more records not used</span>}
      </span>
      {onPin !== undefined && state !== "chosen" && hasValue && (
        <span role="cell" className="justify-self-end">
          <Button variant="ghost" size="sm" onClick={() => onPin(field.name, source)}>
            Use this value
          </Button>
        </span>
      )}
    </div>
  );
}
