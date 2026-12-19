import { useRef, useState } from "react";
import { Download } from "lucide-react";
import { Popover, handleMenuKeyDown } from "../../../components/Popover";

interface CanonDownloadMenuProps {
  /** The canon run to export. */
  runId: number | string;
  /** Entity kind; BibTeX and CSL-JSON exist for work runs only. */
  kind: string;
  /** When set, export the one entity instead of the whole run. */
  entityIndex?: number;
}

/**
 * Download menu for a canon run or one of its entities: BibTeX and
 * CSL-JSON for works, SKG-IF JSON-LD for every kind.
 */
export function CanonDownloadMenu({ runId, kind, entityIndex }: CanonDownloadMenuProps) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  const base = entityIndex === undefined ? `/api/canon/runs/${runId}/export` : `/api/canon/runs/${runId}/entities/${entityIndex}/export`;
  const formats = [
    ...(kind === "work"
      ? [
          { id: "bibtex", label: "BibTeX (.bib)" },
          { id: "csl", label: "CSL-JSON (.json)" },
        ]
      : []),
    { id: "skg-if", label: "SKG-IF JSON-LD (.jsonld)" },
  ];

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
        Download
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} align="end" className="w-56">
        <ul
          role="menu"
          aria-label="Canon export formats"
          className="flex flex-col"
          onKeyDown={(event) => handleMenuKeyDown(event, () => setOpen(false), anchor)}
        >
          {formats.map((format) => (
            <li key={format.id} role="none">
              <a
                role="menuitem"
                href={`${base}?format=${format.id}`}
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
