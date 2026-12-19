import { useRef, useState } from "react";
import { Download } from "lucide-react";
import { discrepanciesDownloadUrl } from "../../../lib/canon";
import { Popover, handleMenuKeyDown } from "../../../components/Popover";

interface DiscrepancyMenuProps {
  runId: number;
  includeMinor: boolean;
}

/** Download menu for a run's discrepancies: CSV, Markdown, JSON. */
export function DiscrepancyMenu({ runId, includeMinor }: DiscrepancyMenuProps) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  const formats = [
    { id: "csv", label: "CSV" },
    { id: "md", label: "Markdown" },
    { id: "json", label: "JSON" },
  ] as const;

  return (
    <>
      <button
        ref={anchor}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((previous) => !previous)}
        className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[var(--radius-base)] border border-border bg-surface px-2.5 text-label font-medium hover:bg-surface-muted"
      >
        <Download size={14} aria-hidden />
        Discrepancies
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} align="end" className="w-44">
        <ul
          role="menu"
          aria-label="Discrepancy formats"
          className="flex flex-col"
          onKeyDown={(event) => handleMenuKeyDown(event, () => setOpen(false), anchor)}
        >
          {formats.map((format) => (
            <li key={format.id} role="none">
              <a
                role="menuitem"
                href={discrepanciesDownloadUrl(runId, format.id, includeMinor)}
                download
                onClick={() => setOpen(false)}
                className="block rounded-[var(--radius-small)] px-2 py-1.5 text-label hover:bg-surface-muted"
              >
                {format.label}
              </a>
            </li>
          ))}
        </ul>
      </Popover>
    </>
  );
}
