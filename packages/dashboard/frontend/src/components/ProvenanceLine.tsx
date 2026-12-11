import type { HttpExchange } from "../api/types";
import { formatBytes, formatDuration } from "../lib/format";
import { safeUrl } from "../lib/safeUrl";
import { Disclosure } from "./Disclosure";
import { RelativeTime } from "./RelativeTime";
import { SourceChip } from "./SourceMark";

interface ProvenanceLineProps {
  /** The source behind the values below this line. */
  source: string;
  /** The source's documentation page. */
  docsUrl?: string;
  /** What was called, in plain words: "Works, search (25 results)". */
  call: string;
  fetchedAt: string | null;
  /** True when the answer came from the local store. */
  fromCache?: boolean;
  /** Replaces the built-in cache wording, for example "3 stored, 2 fetched". */
  cacheNote?: string;
  /** Number of HTTP requests behind the data; expands to the list. */
  http?: HttpExchange[];
}

/** One provenance line above a data view: source, call, when it was
 * fetched, whether it came from the cache, and the HTTP exchanges. */
export function ProvenanceLine({ source, docsUrl, call, fetchedAt, fromCache = false, cacheNote, http }: ProvenanceLineProps) {
  const title = source.charAt(0).toUpperCase() + source.slice(1);
  const docsHref = docsUrl === undefined ? null : safeUrl(docsUrl);
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-micro text-muted">
      <SourceChip source={source} />
      {docsHref !== null && (
        <a href={docsHref} target="_blank" rel="noreferrer" className="text-accent-text hover:underline">
          {title}
        </a>
      )}
      <span>{call}</span>
      {fetchedAt !== null && (
        <span className="inline-flex items-center gap-1">
          <span aria-hidden>·</span>
          <RelativeTime date={fetchedAt} />
        </span>
      )}
      {cacheNote !== undefined ? (
        <span className="text-muted">({cacheNote})</span>
      ) : (
        fromCache && <span className="text-muted">(from the local cache)</span>
      )}
      {http !== undefined && http.length > 0 && <HttpExchanges http={http} />}
    </div>
  );
}

/** What the HTTP exchanges behind a view look like, split by reuse. */
function HttpExchanges({ http }: { http: HttpExchange[] }) {
  const made = http.filter((exchange) => !exchange.reused);
  const stored = http.filter((exchange) => exchange.reused);
  return (
    <>
      {made.length > 0 && (
        <Disclosure summary={`${made.length} HTTP request${made.length === 1 ? "" : "s"}`}>
          <ExchangeList exchanges={made} />
        </Disclosure>
      )}
      {stored.length > 0 && (
        <Disclosure summary={`${stored.length} stored response${stored.length === 1 ? "" : "s"}`}>
          <ExchangeList exchanges={stored} />
        </Disclosure>
      )}
    </>
  );
}

function ExchangeList({ exchanges }: { exchanges: HttpExchange[] }) {
  return (
    <ul className="ml-4 flex flex-col gap-0.5">
      {exchanges.map((exchange) => (
        <li key={exchange.id} className="flex flex-wrap items-center gap-x-2 font-mono">
          <span>{exchange.method}</span>
          <span className="text-accent-text">
            <a href={exchange.body_url} target="_blank" rel="noreferrer">
              {exchange.url}
            </a>
          </span>
          <span className={exchange.status >= 400 ? "text-conflict" : ""}>{exchange.status}</span>
          <span className="text-muted">
            {formatBytes(exchange.size)}
            {exchange.duration_ms !== null && ` · ${formatDuration(exchange.duration_ms)}`}
          </span>
        </li>
      ))}
    </ul>
  );
}
