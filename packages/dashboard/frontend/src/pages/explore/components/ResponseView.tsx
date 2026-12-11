import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import type { HttpExchange } from "../../../api/types";
import { RelativeTime } from "../../../components/RelativeTime";
import { Skeleton } from "../../../components/Skeleton";
import { formatBytes, formatDuration } from "../../../lib/format";
import { fetchHttpBody } from "../api";

interface ResponseViewProps {
  exchanges: HttpExchange[];
}

const MAX_BODY = 2 * 1024 * 1024;

/** The Response tab: HTTP exchanges and the raw body behind one of them. */
export function ResponseView({ exchanges }: ResponseViewProps) {
  const [selected, setSelected] = useState<number | null>(exchanges[0]?.id ?? null);
  const active = exchanges.find((exchange) => exchange.id === selected) ?? exchanges[0];

  const body = useQuery({
    queryKey: ["http-body", active?.id ?? null],
    queryFn: () => fetchHttpBody(active!.id),
    enabled: active !== undefined,
    staleTime: Infinity,
    retry: false,
  });

  if (active === undefined) {
    return <p className="text-label text-muted">No HTTP request ran for this result.</p>;
  }

  const raw = body.data ?? "";
  const truncated = raw.length > MAX_BODY;
  const text = truncated ? raw.slice(0, MAX_BODY) : raw;
  const pretty = maybePrettyJson(text, active.content_type);

  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(16rem,20rem)_minmax(0,1fr)]">
      <ul className="flex min-w-0 flex-col gap-1" aria-label="HTTP exchanges">
        {exchanges.map((exchange) => (
          <li key={exchange.id}>
            <button
              type="button"
              aria-pressed={exchange.id === active.id}
              onClick={() => setSelected(exchange.id)}
              className={`w-full min-w-0 cursor-pointer rounded-[var(--radius-base)] border px-2 py-1.5 text-left ${
                exchange.id === active.id
                  ? "border-accent bg-surface"
                  : "border-transparent hover:bg-surface-muted"
              }`}
            >
              <span className="flex items-center gap-2 text-label">
                <span className="text-muted">{exchange.method}</span>
                <span className={exchange.status >= 400 ? "text-conflict" : "text-agree"}>
                  {exchange.status}
                </span>
                <span className="ml-auto text-micro text-muted tabular-nums">
                  {formatBytes(exchange.size)}
                </span>
              </span>
              <span className="block truncate font-mono text-micro text-muted" title={exchange.url}>
                {exchange.url}
              </span>
            </button>
          </li>
        ))}
      </ul>

      <div className="flex min-w-0 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 font-mono text-micro text-muted">
          <span>{active.method}</span>
          <span className={active.status >= 400 ? "text-conflict" : "text-agree"}>{active.status}</span>
          <span className="break-all">{active.url}</span>
        </div>
        <p className="flex flex-wrap items-center gap-x-2 text-micro text-muted">
          {active.content_type !== null && <span>{active.content_type}</span>}
          <span className="tabular-nums">{formatBytes(active.size)}</span>
          {active.duration_ms !== null && <span className="tabular-nums">{formatDuration(active.duration_ms)}</span>}
          fetched <RelativeTime date={active.fetched_at} />
          <a
            href={active.body_url}
            download
            className="text-accent-text hover:underline"
          >
            {truncated ? "Download full body" : "Download"}
          </a>
        </p>

        {body.isPending && (
          <div role="status" aria-label="Loading body" className="flex flex-col gap-2">
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        )}
        {body.isError && (
          <p role="alert" className="flex items-center gap-1.5 text-label text-conflict">
            <CircleAlert size={14} aria-hidden />
            The stored body of this response could not be loaded.
          </p>
        )}
        {body.isSuccess && (
          <pre
            className="max-h-[calc(100dvh-20rem)] min-h-40 overflow-auto rounded-[var(--radius-base)] border border-border bg-surface p-3 font-mono text-label leading-relaxed break-all whitespace-pre-wrap"
            aria-label="Raw response body"
          >
            {pretty}
          </pre>
        )}
        {truncated && <p className="text-micro text-muted">The body is shown up to 2 MB.</p>}
      </div>
    </div>
  );
}

function maybePrettyJson(text: string, contentType: string | null): string {
  if (contentType === null || !contentType.includes("json")) return text;
  try {
    return JSON.stringify(JSON.parse(text) as unknown, null, 2);
  } catch {
    return text;
  }
}

