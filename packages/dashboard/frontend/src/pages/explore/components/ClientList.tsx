import { useMemo, useState } from "react";
import type { ClientSpec, SettingsView } from "../../../api/types";
import { Input } from "../../../components/Input";
import { Select } from "../../../components/Select";

interface ClientListProps {
  clients: ClientSpec[];
  settings?: SettingsView;
  selectedModule: string | null;
  onSelect: (module: string) => void;
}

interface KeyStatus {
  /** Text such as "key set" or null when nothing to report. */
  note: string | null;
  tone: "ok" | "minor";
}

export type { KeyStatus };

/** Does one client have its secret settings filled in, and are any required ones missing? */
export function keyStatus(client: ClientSpec, settings?: SettingsView): KeyStatus {
  const saved = settings?.clients.find((entry) => entry.module === client.module);
  const values = saved?.values ?? [];
  const secrets = client.settings.filter((field) => field.secret);
  if (secrets.length === 0) return { note: null, tone: "ok" };
  const set = secrets.some((field) => values.some((value) => value.name === field.name && value.is_set));
  if (set) return { note: "key set", tone: "ok" };
  const requiredMissing = secrets.some(
    (field) => field.doc !== null && field.doc !== undefined && /required/i.test(field.doc),
  );
  if (requiredMissing) return { note: "needs key", tone: "minor" };
  return { note: null, tone: "ok" };
}

/**
 * The client list: filter input, alphabetical rows with module and key
 * status. From 1280px it is a scrollable list; below that a select.
 */
export function ClientList({ clients, settings, selectedModule, onSelect }: ClientListProps) {
  const [filter, setFilter] = useState("");

  const filtered = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const sorted = [...clients].sort((a, b) => a.title.localeCompare(b.title));
    if (needle === "") return sorted;
    return sorted.filter((client) => {
      const haystack = [
        client.title,
        client.module,
        ...client.resources.map((resource) => resource.name),
        ...client.client_methods.map((method) => method.name),
      ];
      return haystack.some((text) => text.toLowerCase().includes(needle));
    });
  }, [clients, filter]);

  const statuses = useMemo(() => {
    const map = new Map<string, KeyStatus>();
    for (const client of clients) map.set(client.module, keyStatus(client, settings));
    return map;
  }, [clients, settings]);

  return (
    <div className="flex flex-col gap-2">
      <Input
        type="search"
        value={filter}
        placeholder="Filter clients"
        aria-label="Filter clients"
        onChange={(event) => setFilter(event.target.value)}
      />
      {/* Below 1280px the client list collapses into a select. */}
      <div className="xl:hidden">
        <Select
          aria-label="Client"
          value={selectedModule ?? ""}
          onChange={(event) => {
            if (event.target.value !== "") onSelect(event.target.value);
          }}
        >
          <option value="" disabled>
            Pick a client
          </option>
          {filtered.map((client) => {
            const note = statuses.get(client.module)?.note;
            return (
              <option key={client.module} value={client.module}>
                {note === null || note === undefined ? client.title : `${client.title} — ${note}`}
              </option>
            );
          })}
        </Select>
      </div>
      <ul className="hidden min-h-0 flex-col gap-0.5 overflow-y-auto xl:flex" aria-label="Clients">
          {filtered.map((client) => {
            const selected = client.module === selectedModule;
            const status = statuses.get(client.module);
            return (
              <li key={client.module}>
                <button
                  type="button"
                  aria-current={selected || undefined}
                  onClick={() => onSelect(client.module)}
                  className={`w-full cursor-pointer rounded-[var(--radius-base)] px-2 py-1.5 text-left hover:bg-surface-muted ${
                    selected ? "bg-surface shadow-[inset_2px_0_0_var(--signal-orange)]" : ""
                  }`}
                >
                  <span className="flex items-baseline justify-between gap-2">
                    <span className="text-label font-medium text-text">{client.title}</span>
                    {status?.note !== null && status !== undefined && (
                      <span className={`text-micro ${status.tone === "minor" ? "text-minor" : "text-muted"}`}>
                        {status.note}
                      </span>
                    )}
                  </span>
                  <span className="block font-mono text-micro text-muted">{client.module}</span>
                </button>
              </li>
            );
          })}
          {filtered.length === 0 && (
            <li className="px-2 py-1.5 text-label text-muted">No client matches the filter.</li>
          )}
      </ul>
    </div>
  );
}
