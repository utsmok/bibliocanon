import { useState } from "react";
import { ChevronRight } from "lucide-react";
import type { AskView, SourceFailure } from "../api/types";
import { formatDuration } from "../lib/format";
import { askOutcome, groupAsksByRound, traceTimeline } from "../lib/canon";
import { sourceInfo } from "../lib/sources";
import { Tooltip } from "./Tooltip";

interface TraceWaterfallProps {
  asks: AskView[];
  /** Opens the record inspector for one found record. */
  onOpenRecord?: (source: string, recordId: string) => void;
  /** Live line above the rounds while the job runs. */
  progressLine?: string;
}

/**
 * One row per ask, grouped by round, on a shared time axis from the first
 * ask's start. Cached asks draw a hollow bar and say "stored". A row
 * expands to the found records, the raw responses, and the failures.
 */
export function TraceWaterfall({ asks, onOpenRecord, progressLine }: TraceWaterfallProps) {
  const rounds = groupAsksByRound(asks);
  const timeline = traceTimeline(asks);
  const axisLabel = `Time axis from 0 to ${formatDuration(timeline.length)}`;

  return (
    <div className="flex flex-col gap-4">
      {progressLine !== undefined && (
        <p role="status" className="text-label text-muted">
          {progressLine}
        </p>
      )}
      {rounds.map((round) => (
        <section key={round.round} className="flex flex-col gap-1">
          <h3 className="text-title text-text">
            Round {round.round}
            <span className="ml-2 text-body font-normal text-muted">{round.note}</span>
          </h3>
          <div role="table" aria-label={`Asks of round ${round.round}`} className="flex flex-col">
            {round.asks.map((ask, index) => (
              <TraceRow
                key={`${ask.source}-${ask.started_at}-${index}`}
                ask={ask}
                timeline={timeline}
                axisLabel={axisLabel}
                onOpenRecord={onOpenRecord}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function TraceRow({
  ask,
  timeline,
  axisLabel,
  onOpenRecord,
}: {
  ask: AskView;
  timeline: { start: number; length: number };
  axisLabel: string;
  onOpenRecord?: (source: string, recordId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const startOffset = Date.parse(ask.started_at) - timeline.start;
  const left = Math.min(100, (startOffset / timeline.length) * 100);
  const width = Math.max(0.75, Math.min(100 - left, (ask.duration_ms / timeline.length) * 100));
  const info = sourceInfo(ask.source);
  const firstPid = ask.pids[0] ?? "";
  const restPids = ask.pids.length - 1;
  const expandable =
    onOpenRecord !== undefined &&
    (Object.keys(ask.found).length > 0 || ask.response_ids.length > 0 || ask.failures.length > 0);

  const row = (
    <div
      role="row"
      className="grid grid-cols-[10rem_minmax(12rem,1fr)_11rem_minmax(10rem,1fr)_4.5rem] items-center gap-2 border-b border-border py-1 text-label"
      onClick={expandable ? () => setOpen((previous) => !previous) : undefined}
    >
      <span role="cell" className="flex items-center gap-1.5" data-source={ask.source}>
        {expandable && (
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              setOpen((previous) => !previous);
            }}
            aria-expanded={open}
            aria-label={`Details for ${info.title} ask`}
            className="cursor-pointer rounded-[2px] p-0.5 hover:bg-surface-muted"
          >
            <ChevronRight
              size={12}
              aria-hidden
              className={`shrink-0 text-muted transition-transform duration-150 ${open ? "rotate-90" : ""}`}
            />
          </button>
        )}
        <span aria-hidden className="size-1.5 rounded-[2px]" style={{ background: info.hue }} />
        {info.title}
      </span>
      <span role="cell" className="min-w-0">
        <Tooltip content={ask.pids.join("\n")}>
          <span className="block truncate font-mono text-label" title={undefined}>
            {firstPid}
            {restPids > 0 ? ` +${restPids}` : ""}
          </span>
        </Tooltip>
      </span>
      <span role="cell" className={ask.failures.length > 0 ? "text-conflict" : ask.not_found.length === ask.pids.length && ask.not_found.length > 0 ? "text-muted" : ""}>
        {askOutcome(ask)}
      </span>
      <span role="cell" aria-label={axisLabel} className="relative h-4 min-w-24">
        <span
          aria-hidden
          className={`absolute top-1/2 h-2 -translate-y-1/2 rounded-[2px] ${
            ask.cached ? "border border-control bg-transparent" : "bg-control"
          }`}
          style={{ left: `${left}%`, width: `${width}%` }}
        />
        {ask.cached && (
          <span className="absolute right-0 top-1/2 -translate-y-1/2 text-micro text-muted">stored</span>
        )}
      </span>
      <span role="cell" className="text-right tabular-nums text-muted">{formatDuration(ask.duration_ms)}</span>
    </div>
  );

  return (
    <div role="rowgroup">
      {row}
      {open && expandable && (
        <div role="row">
          <div role="cell" className="mb-2 ml-4 flex flex-col gap-1 border-l border-border py-1 pl-3 text-label">
            {Object.entries(ask.found).map(([pid, records]) =>
              records.map((record) => {
                const colon = record.indexOf(":");
                const source = colon === -1 ? record : record.slice(0, colon);
                const recordId = colon === -1 ? record : record.slice(colon + 1);
                return (
                  <div key={record} className="flex items-center gap-2">
                    <span className="text-muted">{pid} found</span>
                    {onOpenRecord !== undefined && (
                      <button type="button" className="text-accent-text hover:underline" onClick={() => onOpenRecord(source, recordId)}>
                        {record}
                      </button>
                    )}
                  </div>
                );
              }),
            )}
            {ask.response_ids.map((id) => (
              <div key={id}>
                <span className="text-muted">Raw response </span>
                <a href={`/api/canon/responses/${id}`} download className="text-accent-text hover:underline">
                  /api/canon/responses/{id}
                </a>
              </div>
            ))}
            {ask.failures.map((failure, index) => (
              <FailureNote key={index} failure={failure} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * One failure of an ask: the source's message, then the line that says what
 * to do next. A failure stored before classes existed has no second line.
 */
export function FailureNote({ failure }: { failure: SourceFailure }) {
  return (
    <div>
      <div className="text-conflict">
        {typeof failure.source === "string" ? `${failure.source}: ` : ""}
        {typeof failure.message === "string" ? failure.message : String(failure.error_type ?? "failed")}
      </div>
      {failure.next_action !== undefined && <div>{failure.next_action}</div>}
    </div>
  );
}
