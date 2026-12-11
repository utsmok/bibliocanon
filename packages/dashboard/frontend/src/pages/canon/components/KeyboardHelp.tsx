import { useRef, useState } from "react";
import { Keyboard } from "lucide-react";
import { Popover } from "../../../components/Popover";

const SHORTCUTS = [
  { keys: "/", text: "Find an identifier (top bar)" },
  { keys: "1 to 6", text: "Switch tabs" },
  { keys: "[ and ]", text: "Previous and next entity" },
  { keys: "j and k", text: "Next and previous field row" },
  { keys: "o or Enter", text: "Open or close the field's comparison" },
  { keys: "Escape", text: "Close the record inspector" },
];

/** The page footer's keyboard button: lists every shortcut of the canon pages. */
export function KeyboardHelp() {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);

  return (
    <>
      <button
        ref={anchor}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((previous) => !previous)}
        className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[var(--radius-base)] border border-border bg-surface px-2.5 text-label font-medium hover:bg-surface-muted"
      >
        <Keyboard size={14} aria-hidden />
        Keyboard
      </button>
      <Popover open={open} onClose={() => setOpen(false)} anchor={anchor} align="end" className="w-80">
        <ul role="list" className="flex flex-col gap-1 text-label">
          {SHORTCUTS.map((shortcut) => (
            <li key={shortcut.keys} className="flex items-baseline gap-2">
              <kbd className="min-w-20 rounded-[var(--radius-small)] bg-surface-muted px-1.5 py-0.5 font-mono text-micro">
                {shortcut.keys}
              </kbd>
              <span>{shortcut.text}</span>
            </li>
          ))}
        </ul>
      </Popover>
    </>
  );
}
