/** Formatting helpers for dates, numbers, and metadata values. */

const dateFormatter = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const dateTimeFormatter = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

const numberFormatter = new Intl.NumberFormat("en-GB");

/**
 * Turn a field name such as `publication_date` or `publicationDate`
 * into a label such as "Publication date".
 */
export function humanize(name: string): string {
  const words = name
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .split(/[\s_-]+/)
    .filter((word) => word.length > 0);
  if (words.length === 0) return name;
  const first = words[0]!.charAt(0).toUpperCase() + words[0]!.slice(1);
  return [first, ...words.slice(1).map((word) => word.toLowerCase())].join(" ");
}

/** ISO timestamp, shown with the time. Returns the input when unparseable. */
export function formatDateTime(value: string | Date): string {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return dateTimeFormatter.format(date);
}

/**
 * A date value that may be partial ("2021", "2021-05") or a full ISO
 * timestamp. Partial dates keep their precision: "May 2021", "2021".
 */
export function formatDate(value: string): string {
  const full = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (full) {
    return dateFormatter.format(new Date(`${full[0]}T00:00:00Z`));
  }
  const yearMonth = /^(\d{4})-(\d{2})$/.exec(value);
  if (yearMonth) {
    const month = new Date(`${value}-01T00:00:00Z`);
    if (!Number.isNaN(month.getTime())) {
      return `${month.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })} ${yearMonth[1]}`;
    }
  }
  const year = /^\d{4}$/.exec(value);
  if (year) return value;
  return formatDateTime(value);
}

/** Grouped number: 1234567 -> "1,234,567". */
export function formatNumber(value: number): string {
  return numberFormatter.format(value);
}

/** Byte counts: 950 -> "950 B", 2048 -> "2.0 kB". */
export function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  const units = ["kB", "MB", "GB", "TB"] as const;
  let scaled = value;
  let unit: (typeof units)[number] = "kB";
  for (const candidate of units) {
    unit = candidate;
    scaled = scaled / 1024;
    if (scaled < 1024 || candidate === "TB") break;
  }
  return `${scaled >= 100 ? Math.round(scaled) : scaled.toFixed(1)} ${unit}`;
}

/** Durations: 850 -> "850 ms", 2400 -> "2.4 s", 3725_000 -> "1 h 02 m". */
export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) {
    const seconds = ms / 1000;
    return `${seconds >= 100 ? Math.round(seconds) : seconds.toFixed(1)} s`;
  }
  const totalSeconds = Math.round(ms / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) return `${hours} h ${String(minutes).padStart(2, "0")} m`;
  return `${minutes} m ${String(seconds).padStart(2, "0")} s`;
}

/** Short relative time: "just now", "5 m ago", "2 h ago", "3 d ago". */
export function formatRelative(value: string | Date, now: Date = new Date()): string {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const seconds = Math.round((now.getTime() - date.getTime()) / 1000);
  if (seconds < 45) return "just now";
  if (seconds < 3600) return `${Math.round(seconds / 60)} m ago`;
  if (seconds < 86_400) return `${Math.round(seconds / 3600)} h ago`;
  const days = Math.round(seconds / 86_400);
  if (days < 30) return `${days} d ago`;
  return dateFormatter.format(date);
}

export type ValueKind =
  | "url"
  | "doi"
  | "orcid"
  | "ror"
  | "issn"
  | "email"
  | "date"
  | "long"
  | "text";

/** Guess what kind of value this is, so views can link or trim it. */
export function classifyValue(value: unknown): ValueKind {
  if (typeof value !== "string") return "text";
  const trimmed = value.trim();
  if (trimmed.length === 0) return "text";
  if (/^https?:\/\//i.test(trimmed)) return "url";
  if (/^10\.\d{4,9}\//.test(trimmed)) return "doi";
  if (/^\d{4}-\d{4}-\d{4}-\d{3}[\dXx]$/.test(trimmed)) return "orcid";
  if (/^0[a-hjkmnp-tv-z0-9]{8}$/.test(trimmed)) return "ror";
  if (/^\d{4}-\d{3}[\dXx]$/.test(trimmed)) return "issn";
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) return "email";
  if (/^\d{4}(-\d{2})?(-\d{2})?$/.test(trimmed)) return "date";
  if (trimmed.length > 160 || trimmed.includes("\n")) return "long";
  return "text";
}

/** Compact display of a run's args: "issn = 1234-5678, from = 2020". */
export function formatArgsSummary(args: Record<string, unknown>, maxPairs = 3): string {
  const pairs = Object.entries(args).map(
    ([key, value]) => `${key} = ${typeof value === "string" ? value : JSON.stringify(value)}`,
  );
  if (pairs.length === 0) return "";
  if (pairs.length <= maxPairs) return pairs.join(", ");
  return `${pairs.slice(0, maxPairs).join(", ")}, +${pairs.length - maxPairs}`;
}
