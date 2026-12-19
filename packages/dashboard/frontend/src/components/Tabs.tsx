import { createContext, useContext, useId, type ReactNode } from "react";
import { useSearchParams } from "react-router";

const TabGroupContext = createContext<string | null>(null);

/**
 * Generates one shared ID prefix for a `<Tabs>` bar and its sibling
 * `<TabPanel>`s so multiple tab sets on the same page never collide.
 */
export function TabGroup({ children }: { children: ReactNode }) {
  const prefix = useId();
  return <TabGroupContext.Provider value={prefix}>{children}</TabGroupContext.Provider>;
}

export interface TabSpec {
  /** Tab id, stored in the URL when `param` is set. */
  id: string;
  label: string;
  /** Optional count shown after the label in muted text. */
  count?: number;
}

interface TabsProps {
  tabs: TabSpec[];
  value: string;
  onChange: (id: string) => void;
  /** Accessible name of the tablist. */
  label: string;
  /** When set, the selected tab is stored in this URL search parameter. */
  param?: string;
}

/**
 * Text tabs with an orange underline on the current tab. Selection follows
 * focus with arrow keys, per the tabbed-interface guidance. Panels use
 * `<TabPanel>`; when `param` is given the page should pass `value` read
 * from that search parameter so the tab survives a reload or share.
 */
export function Tabs({ tabs, value, onChange, label, param }: TabsProps) {
  const [, setSearchParams] = useSearchParams();
  const groupPrefix = useContext(TabGroupContext);

  function select(id: string) {
    onChange(id);
    if (param !== undefined) {
      setSearchParams(
        (previous) => {
          const next = new URLSearchParams(previous);
          next.set(param, id);
          return next;
        },
        { replace: true },
      );
    }
  }

  function onKeyDown(event: React.KeyboardEvent) {
    const index = tabs.findIndex((tab) => tab.id === value);
    let next: number | null = null;
    if (event.key === "ArrowRight") next = Math.min(index + 1, tabs.length - 1);
    if (event.key === "ArrowLeft") next = Math.max(index - 1, 0);
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = tabs.length - 1;
    if (next !== null) {
      event.preventDefault();
      select(tabs[next]!.id);
      document.getElementById(tabId(groupPrefix, tabs[next]!.id))?.focus();
    }
  }

  return (
    <div role="tablist" aria-label={label} onKeyDown={onKeyDown} className="flex gap-4 overflow-x-auto border-b border-border">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          id={tabId(groupPrefix, tab.id)}
          type="button"
          role="tab"
          aria-selected={tab.id === value}
          aria-controls={panelId(groupPrefix, tab.id)}
          tabIndex={tab.id === value ? 0 : -1}
          onClick={() => select(tab.id)}
          className="tab-underline -mb-px flex cursor-pointer flex-none items-center gap-1.5 whitespace-nowrap border-b-2 border-transparent px-1 py-2 text-label font-medium text-muted hover:text-text aria-selected:border-accent aria-selected:text-text"
        >
          {tab.label}
          {tab.count !== undefined && <span className="text-micro text-muted">{formatCount(tab.count)}</span>}
        </button>
      ))}
    </div>
  );
}

function tabId(prefix: string | null, id: string): string {
  return prefix === null ? `tab-${id}` : `${prefix}-tab-${id}`;
}

function panelId(prefix: string | null, id: string): string {
  return prefix === null ? `${id}-panel` : `${prefix}-${id}-panel`;
}

function formatCount(count: number): string {
  return count > 999 ? "999+" : String(count);
}

interface TabPanelProps {
  /** Must match the tab id. */
  id: string;
  /** False hides the panel without unmounting the active one's siblings. */
  active: boolean;
  children: ReactNode;
}

/** The panel for one tab; inactive panels are hidden, not destroyed. */
export function TabPanel({ id, active, children }: TabPanelProps) {
  const groupPrefix = useContext(TabGroupContext);
  return (
    <div id={panelId(groupPrefix, id)} role="tabpanel" aria-labelledby={tabId(groupPrefix, id)} hidden={!active}>
      {children}
    </div>
  );
}
