import { useSyncExternalStore } from "react";
import { formatDateTime, formatRelative } from "../lib/format";
import { Tooltip } from "./Tooltip";

const TICK_MS = 30_000;
const listeners = new Set<() => void>();
let currentNow = new Date();
let intervalId: ReturnType<typeof setInterval> | undefined;

/** Shared 30-second clock subscription used by every mounted RelativeTime. */
export function subscribeRelativeTime(listener: () => void): () => void {
  listeners.add(listener);
  if (intervalId === undefined) {
    currentNow = new Date();
    intervalId = setInterval(() => {
      currentNow = new Date();
      for (const notify of listeners) notify();
    }, TICK_MS);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && intervalId !== undefined) {
      clearInterval(intervalId);
      intervalId = undefined;
    }
  };
}

export function getRelativeTimeSnapshot(): Date {
  return currentNow;
}

interface RelativeTimeProps {
  /** ISO timestamp or Date. */
  date: string | Date;
}

/** "2 h ago" as a <time> element; the tooltip holds the exact timestamp. */
export function RelativeTime({ date }: RelativeTimeProps) {
  const now = useSyncExternalStore(
    subscribeRelativeTime,
    getRelativeTimeSnapshot,
    getRelativeTimeSnapshot,
  );

  const iso = date instanceof Date ? date.toISOString() : date;
  const absolute = date instanceof Date ? formatDateTime(date) : formatDateTime(iso);
  return (
    <Tooltip content={absolute}>
      <time dateTime={iso} className="whitespace-nowrap">
        {formatRelative(date, now)}
      </time>
    </Tooltip>
  );
}
