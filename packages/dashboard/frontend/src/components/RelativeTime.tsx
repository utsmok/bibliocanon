import { useEffect, useState } from "react";
import { formatDateTime, formatRelative } from "../lib/format";
import { Tooltip } from "./Tooltip";

interface RelativeTimeProps {
  /** ISO timestamp or Date. */
  date: string | Date;
}

/** "2 h ago" as a <time> element; the tooltip holds the exact timestamp. */
export function RelativeTime({ date }: RelativeTimeProps) {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(timer);
  }, []);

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
