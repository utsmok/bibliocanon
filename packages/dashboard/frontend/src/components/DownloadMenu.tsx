import { useRef, useState } from "react";
import { Download, TriangleAlert } from "lucide-react";
import { Popover, handleMenuKeyDown } from "./Popover";

const FORMATS = [
  { id: "json", label: "JSON" },
  { id: "ndjson", label: "NDJSON" },
  { id: "csv", label: "CSV" },
  { id: "parquet", label: "Parquet" },
  { id: "pickle", label: "Pickle" },
] as const;

interface DownloadMenuProps {
  /** The run whose result the formats export. */
  runId: number;
}

/** Menu of export formats; each entry is a plain download link. */
export function DownloadMenu({ runId }: DownloadMenuProps) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((previous) => !previous)}
        className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[var(--radius-base)] border border-border bg-surface px-2.5 text-label font-medium hover:bg-surface-muted"
      >
        <Download size={14} aria-hidden />
        Download
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={buttonRef} align="end" className="w-48">
        <ul
          role="menu"
          aria-label="Download formats"
          className="flex flex-col"
          onKeyDown={(event) => handleMenuKeyDown(event, () => setOpen(false), buttonRef)}
        >
          {FORMATS.map((format) => (
            <li key={format.id} role="none">
              <a
                role="menuitem"
                href={`/api/runs/${runId}/export?format=${format.id}`}
                download
                onClick={() => setOpen(false)}
                className="block rounded-[var(--radius-small)] px-2 py-1.5 text-label hover:bg-surface-muted"
              >
                {format.label}
              </a>
              {format.id === "pickle" && (
                <p className="flex items-start gap-1 px-2 pb-1 text-micro text-minor">
                  <TriangleAlert size={12} className="mt-0.5 shrink-0" aria-hidden />
                  Pickle files run code when loaded. Only open ones you trust.
                </p>
              )}
            </li>
          ))}
        </ul>
      </Popover>
    </>
  );
}
