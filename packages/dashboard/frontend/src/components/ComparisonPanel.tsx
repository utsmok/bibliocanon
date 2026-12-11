import type { FieldView, SourceView } from "../api/types";
import { markState } from "../lib/canon";
import { humanize } from "../lib/format";
import { safeUrl } from "../lib/safeUrl";
import { sourceInfo } from "../lib/sources";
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
}

/**
 * The open state of a field row: the rule that chose the value, then one
 * row per source with its own value, state, fetch date, and the links to
 * the record, the raw response, and the place to report a fix. Union
 * fields show the merge matrix instead of per-source rows.
 */
export function ComparisonPanel({ field, sources, order, kind, onOpenRecord, onOpenField }: ComparisonPanelProps) {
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
        <div role="table" aria-label={`Sources of ${field.label}`} className="flex flex-col">
          {[...ruleOrder, ...restOrder].map((source) => (
            <SourceRow
              key={source}
              source={source}
              field={field}
              kind={kind}
              view={bySource.get(source)}
              onOpenRecord={onOpenRecord}
            />
          ))}
          {field.silent.map((source) => (
            <SourceRow key={source} source={source} field={field} kind={kind} view={bySource.get(source)} onOpenRecord={onOpenRecord} />
          ))}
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
}: {
  source: string;
  field: FieldView;
  kind: string;
  view: SourceView | undefined;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
}) {
  const state = markState(field, source);
  const info = sourceInfo(source);
  const recordIds = view?.record_ids ?? [];
  const fix = field.fix_at[source];
  const fixHref = fix !== undefined && fix.url !== undefined && fix.url !== null ? safeUrl(fix.url) : null;
  const fetched = view?.fetched_at;
  return (
    <div
      role="row"
      data-source={source}
      className="grid grid-cols-[1.5rem_9rem_minmax(14rem,1fr)_7rem_6rem_3.5rem] items-start gap-2 border-b border-border py-1.5 text-label"
    >
      <span className="pt-0.5">
        <SourceMark source={source} state={state} />
      </span>
      <span className="font-medium">{info.title}</span>
      <span className="flex min-w-0 flex-col gap-0.5">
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
      <span className={state === "minor" ? "text-minor" : state === "conflict" ? "text-conflict" : state === "chosen" ? "text-accent-text" : "text-muted"}>
        {STATE_WORDS[state]}
      </span>
      <span className="flex flex-col text-muted">
        {fetched !== undefined && fetched !== null && <span>{new Date(fetched).toLocaleDateString("en-GB")}</span>}
        {view?.response_id !== undefined && view?.response_id !== null && (
          <a href={`/api/canon/responses/${view.response_id}`} target="_blank" rel="noreferrer" className="text-accent-text hover:underline">
            Response
          </a>
        )}
      </span>
      <span className="flex flex-col items-end">
        {recordIds.map((recordId, index) => (
          <button
            key={recordId}
            type="button"
            className="cursor-pointer text-accent-text hover:underline"
            onClick={() => onOpenRecord(source, recordId, kind)}
          >
            {recordIds.length > 1 ? `Record ${index + 1}` : "Record"}
          </button>
        ))}
      </span>
    </div>
  );
}
