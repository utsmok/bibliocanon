import { useEffect, useMemo, useState } from "react";
import { useLocation, useSearchParams } from "react-router";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { errorMessage } from "../../api/client";
import {
  useCanonSources,
  useCacheClear,
  useCacheStats,
  useCatalog,
  useDeleteDismissal,
  useDismissals,
  useOaiTest,
  useSettings,
  useUpdateClientSettings,
  useUpdateDashboardSettings,
} from "../../api/hooks";
import type {
  CanonSettings,
  DashboardSettings,
  DismissalView,
  OaiRepository,
  SettingField,
  SettingValue,
  SettingsView,
} from "../../api/types";
import { DISMISS_REASON_LABELS } from "../../lib/curation";
import { formatBytes, formatDateTime, formatNumber, humanize } from "../../lib/format";
import { sourceInfo } from "../../lib/sources";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { CopyButton } from "../../components/CopyButton";
import { Disclosure } from "../../components/Disclosure";
import { ErrorState } from "../../components/ErrorState";
import { Field } from "../../components/Field";
import { Input } from "../../components/Input";
import { Select } from "../../components/Select";
import { SkeletonRows } from "../../components/Skeleton";
import { Table, TableWrap, Td, Th, Thead, Tr } from "../../components/DataTable";
import { TabGroup, Tabs } from "../../components/Tabs";
import { Textarea } from "../../components/Textarea";
import { keyStatus } from "../explore/components/ClientList";

const CANON_KINDS = ["work", "person", "organization", "venue", "project"] as const;

const SECTIONS = [
  { id: "clients", label: "Clients" },
  { id: "oai", label: "OAI-PMH" },
  { id: "canon", label: "Canon" },
  { id: "curation", label: "Curation" },
  { id: "cache", label: "Cache" },
] as const;

type SectionId = (typeof SECTIONS)[number]["id"];

function isSectionId(value: string | null): value is SectionId {
  return SECTIONS.some((section) => section.id === value);
}

/** The section a `/settings#oai` style hash points at. */
function sectionFromHash(hash: string): SectionId | null {
  const id = hash.replace(/^#/, "");
  return isSectionId(id) ? id : null;
}

/**
 * Settings in four sections: clients, OAI-PMH repositories, canon options,
 * and cache with storage paths. The active section is the `tab` search
 * parameter, and a hash such as `#oai` opens that section directly.
 */
export default function Settings() {
  const settings = useSettings();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const [hashSection, setHashSection] = useState<SectionId | null>(() => sectionFromHash(location.hash));

  useEffect(() => {
    setHashSection(sectionFromHash(location.hash));
  }, [location.hash]);

  const rawTab = searchParams.get("tab");
  const tab: SectionId = isSectionId(rawTab) ? rawTab : (hashSection ?? "clients");

  // A deep link lands before the section exists; scroll once it renders.
  useEffect(() => {
    if (hashSection !== null && settings.data !== undefined) {
      document.getElementById(hashSection)?.scrollIntoView();
    }
  }, [hashSection, settings.data]);

  return (
    <section className="flex flex-col gap-8">
      <header>
        <h1 className="font-[family-name:var(--font-display)] text-page font-bold tracking-[-0.025em]">Settings</h1>
        <p className="mt-1 max-w-prose text-label text-muted">
          Client credentials, OAI-PMH repositories, canon options, cache, and storage paths.
        </p>
      </header>
      {settings.isError && (
        <ErrorState problem="Settings could not be loaded" error={settings.error} onRetry={() => void settings.refetch()} />
      )}
      {settings.isPending && <SkeletonRows rows={4} />}
      {settings.data !== undefined && (
        <TabGroup>
          <Tabs
            label="Settings sections"
            param="tab"
            value={tab}
            onChange={() => {}}
            tabs={SECTIONS.map((section) => ({ id: section.id, label: section.label }))}
          />
          {tab === "clients" && <ClientsSection settings={settings.data} />}
          {tab === "oai" && <OaiSection dashboard={settings.data.dashboard} />}
          {tab === "canon" && <CanonSection dashboard={settings.data.dashboard} />}
          {tab === "curation" && <CurationSection />}
          {tab === "cache" && (
            <div id="cache" className="flex flex-col gap-8">
              <CacheSection />
              <StorageSection />
            </div>
          )}
        </TabGroup>
      )}
    </section>
  );
}

/* ---- Clients ----------------------------------------------------------- */

function ClientsSection({ settings }: { settings: SettingsView }) {
  const catalog = useCatalog();
  const [query, setQuery] = useState("");
  const [onlyConfigured, setOnlyConfigured] = useState(false);
  const valuesByModule = useMemo(() => {
    const map = new Map<string, SettingValue[]>();
    for (const client of settings.clients) map.set(client.module, client.values);
    return map;
  }, [settings.clients]);

  if (catalog.isError) {
    return <ErrorState problem="The client catalog could not be loaded" error={catalog.error} onRetry={() => void catalog.refetch()} />;
  }
  if (catalog.isPending) return <SkeletonRows rows={3} />;

  const configured = new Set(
    settings.clients.filter((client) => client.values.some((value) => value.is_set)).map((client) => client.module),
  );
  const needle = query.trim().toLowerCase();
  const clients = catalog.data.clients
    .filter(
      (client) =>
        needle.length === 0 ||
        client.title.toLowerCase().includes(needle) ||
        client.module.toLowerCase().includes(needle),
    )
    .filter((client) => !onlyConfigured || configured.has(client.module))
    .sort(
      (a, b) =>
        Number(configured.has(b.module)) - Number(configured.has(a.module)) ||
        a.title.localeCompare(b.title),
    );

  return (
    <section id="clients" aria-labelledby="clients-heading" className="flex flex-col gap-3">
      <h2 id="clients-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Clients
      </h2>
      <div className="flex flex-wrap items-center gap-4">
        <Input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Filter clients by name"
          aria-label="Filter clients"
          className="max-w-sm"
        />
        <Checkbox
          label="Configured only"
          checked={onlyConfigured}
          onChange={(event) => setOnlyConfigured(event.target.checked)}
        />
      </div>
      <div className="flex flex-col gap-1">
        {clients.length === 0 && <p className="text-label text-muted">No client matches “{query}”.</p>}
        {clients.map((client) => {
          const status = keyStatus(client, settings);
          return (
            <Disclosure
              key={client.module}
              summary={
                <span className="flex flex-1 flex-wrap items-baseline justify-between gap-2">
                  <span>
                    {client.title} <span className="font-mono text-micro text-muted">{client.module}</span>
                  </span>
                  {status.note !== null ? (
                    <span className={`text-micro ${status.tone === "minor" ? "text-minor" : "text-agree"}`}>
                      {status.note}
                    </span>
                  ) : (
                    configured.has(client.module) && <span className="text-micro text-muted">configured</span>
                  )}
                </span>
              }
            >
              <ClientForm
                key={client.module}
                module={client.module}
                fields={client.settings}
                values={valuesByModule.get(client.module) ?? []}
              />
            </Disclosure>
          );
        })}
      </div>
    </section>
  );
}

interface Draft {
  /** Undefined: unchanged. Null: remove the saved value. */
  [name: string]: unknown;
}

/** The enum options of a settings field, tolerant of schemas without choices. */
export function fieldChoices(field: SettingField): string[] {
  if (!("choices" in field)) return [];
  const choices: unknown = field.choices;
  if (!Array.isArray(choices)) return [];
  return choices.filter((choice): choice is string => typeof choice === "string");
}

function ClientForm({
  module,
  fields,
  values,
}: {
  module: string;
  fields: SettingField[];
  values: SettingValue[];
}) {
  const valueByName = useMemo(() => {
    const map = new Map<string, SettingValue>();
    for (const value of values) map.set(value.name, value);
    return map;
  }, [values]);

  const [draft, setDraft] = useState<Draft>({});
  const [saved, setSaved] = useState(false);
  const update = useUpdateClientSettings(module);

  // Fresh values from the server reset the draft; the Saved note stays
  // until the next edit.
  useEffect(() => {
    setDraft({});
  }, [values]);

  if (fields.length === 0) {
    return <p className="px-4 pb-2 text-label text-muted">This client has no settings.</p>;
  }

  function change(name: string, value: unknown) {
    setDraft((previous) => ({ ...previous, [name]: value }));
    setSaved(false);
  }

  function changedValues(): Record<string, unknown> {
    const payload: Record<string, unknown> = {};
    for (const [name, value] of Object.entries(draft)) {
      if (value !== undefined) payload[name] = value;
    }
    return payload;
  }

  function save() {
    update.mutate(
      { values: changedValues() },
      {
        onSuccess: () => {
          setDraft({});
          setSaved(true);
        },
      },
    );
  }

  return (
    <div className="flex max-w-2xl flex-col gap-3 px-4 pb-3">
      {fields.map((field) => {
        const current = valueByName.get(field.name);
        const draftValue = draft[field.name];
        const isSet = current?.is_set === true;
        return (
          <Field
            key={field.name}
            name={field.name}
            hint={
              [
                current?.hint !== undefined && current.hint !== null ? `Stored value ends on ${current.hint}` : null,
                field.doc,
                `Environment variable: ${field.env}`,
                field.default !== null && field.default !== undefined && field.default !== ""
                  ? `Default: ${JSON.stringify(field.default)}`
                  : null,
              ]
                .filter((part) => part !== null)
                .join(" · ") || undefined
            }
            aside={current !== undefined && current.origin !== "default" && <OriginBadge origin={current.origin} />}
          >
            <SettingInput
              field={field}
              value={draftValue !== undefined ? draftValue : field.secret ? "" : (current?.value ?? null)}
              isSet={isSet}
              onChange={(next) => change(field.name, next)}
            />
          </Field>
        );
      })}
      <div className="flex items-center gap-3">
        <Button variant="primary" size="sm" onClick={save} disabled={update.isPending || Object.values(draft).every((value) => value === undefined)}>
          {update.isPending ? "Saving…" : "Save"}
        </Button>
        {saved && <span className="text-micro text-agree">Saved</span>}
        {update.isError && <span role="alert" className="text-micro text-conflict">{errorMessage(update.error)}</span>}
      </div>
    </div>
  );
}

function OriginBadge({ origin }: { origin: "settings" | "environment" | "default" }) {
  const label = origin === "environment" ? "From environment" : "Saved";
  return <span className="rounded-full border border-border px-2 py-px text-micro text-muted">{label}</span>;
}

export function SettingInput({
  field,
  value,
  isSet,
  onChange,
  id,
  "aria-describedby": ariaDescribedBy,
}: {
  field: SettingField;
  value: unknown;
  /** A saved value exists on the server (never shown for a secret). */
  isSet: boolean;
  onChange: (value: unknown) => void;
  id?: string;
  "aria-describedby"?: string;
}) {
  if (field.secret) {
    // An empty field means "leave as is"; typing replaces, Clear removes.
    return (
      <div className="flex items-center gap-2">
        <Input
          id={id}
          aria-describedby={ariaDescribedBy}
          type="password"
          autoComplete="new-password"
          className="min-w-0 flex-1"
          value={typeof value === "string" ? value : ""}
          placeholder={isSet && value !== null ? "Replace stored value" : "Not set"}
          onChange={(event) => onChange(event.target.value === "" ? undefined : event.target.value)}
        />
        {isSet && (
          <Button variant="ghost" size="sm" onClick={() => onChange(null)}>
            Clear saved value
          </Button>
        )}
      </div>
    );
  }
  switch (field.type) {
    case "boolean":
      return (
        <Checkbox
          id={id}
          aria-describedby={ariaDescribedBy}
          label={humanize(field.name)}
          checked={value === true}
          onChange={(event) => onChange(event.target.checked)}
        />
      );
    case "integer":
    case "number":
      return (
        <Input
          id={id}
          aria-describedby={ariaDescribedBy}
          type="number"
          value={value === null || value === undefined ? "" : String(value)}
          onChange={(event) =>
            onChange(event.target.value === "" ? null : field.type === "integer" ? Number.parseInt(event.target.value, 10) : Number.parseFloat(event.target.value))
          }
        />
      );
    case "enum": {
      const choices = fieldChoices(field);
      const raw = value === null || value === undefined ? "" : String(value);
      const known = choices.includes(raw);
      return (
        <Select
          id={id}
          aria-describedby={ariaDescribedBy}
          value={raw}
          onChange={(event) => onChange(event.target.value === "" ? null : event.target.value)}
        >
          <option value="">Not set</option>
          {!known && raw !== "" && <option value={raw}>{raw}</option>}
          {choices.map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </Select>
      );
    }
    case "string_list":
      return (
        <Textarea
          id={id}
          aria-describedby={ariaDescribedBy}
          placeholder="One value per line"
          value={Array.isArray(value) ? (value as string[]).join("\n") : value === null || value === undefined ? "" : String(value)}
          onChange={(event) =>
            onChange(
              event.target.value === ""
                ? null
                : event.target.value.split("\n").map((line) => line.trim()).filter((line) => line.length > 0),
            )
          }
        />
      );
    case "json":
      return (
        <Textarea
          id={id}
          aria-describedby={ariaDescribedBy}
          placeholder="JSON value"
          value={typeof value === "string" ? value : value === null || value === undefined ? "" : JSON.stringify(value)}
          onChange={(event) => {
            const text = event.target.value;
            if (text === "") return onChange(null);
            try {
              onChange(JSON.parse(text) as unknown);
            } catch {
              onChange(text);
            }
          }}
        />
      );
    case "date":
      return (
        <Input
          id={id}
          aria-describedby={ariaDescribedBy}
          type="date"
          value={typeof value === "string" && value.length > 0 ? value : ""}
          onChange={(event) => onChange(event.target.value === "" ? null : event.target.value)}
        />
      );
    default:
      return (
        <Input
          id={id}
          aria-describedby={ariaDescribedBy}
          value={value === null || value === undefined ? "" : String(value)}
          onChange={(event) => onChange(event.target.value === "" ? null : event.target.value)}
        />
      );
  }
}

/* ---- OAI-PMH repositories ---------------------------------------------- */

const EMPTY_REPO: OaiRepository = { name: "", endpoint: "", metadata_prefix: "oai_dc", set_spec: null };

function OaiSection({ dashboard }: { dashboard: DashboardSettings }) {
  const [repositories, setRepositories] = useState<OaiRepository[]>(dashboard.oai_repositories);
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [draft, setDraft] = useState<OaiRepository>(EMPTY_REPO);
  const [dirty, setDirty] = useState(false);
  const test = useOaiTest();
  const save = useUpdateDashboardSettings();

  useEffect(() => {
    if (!dirty) setRepositories(dashboard.oai_repositories);
  }, [dashboard.oai_repositories, dirty]);

  function persist(next: OaiRepository[]) {
    setRepositories(next);
    setDirty(true);
    save.mutate(
      { ...dashboard, oai_repositories: next },
      { onSuccess: () => setDirty(false), onError: () => setDirty(true) },
    );
  }

  function startEdit(index: number | "new") {
    setEditing(index);
    setDraft(index === "new" ? EMPTY_REPO : { ...repositories[index]! });
  }

  function commitEdit() {
    if (editing === null) return;
    const next = [...repositories];
    if (editing === "new") next.push(draft);
    else next[editing] = draft;
    setEditing(null);
    persist(next);
  }

  const testResult = test.data;

  return (
    <section id="oai" aria-labelledby="oai-heading" className="flex flex-col gap-3">
      <h2 id="oai-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        OAI-PMH repositories
      </h2>
      {repositories.length === 0 && (
        <p className="text-label text-muted">
          No repositories yet. Add an OAI-PMH endpoint to harvest records from it.
        </p>
      )}
      {repositories.length > 0 && (
        <TableWrap label="OAI-PMH repositories">
          <Table dense>
            <Thead>
              <tr>
                <Th scope="col">Name</Th>
                <Th scope="col">Endpoint</Th>
                <Th scope="col">Prefix</Th>
                <Th scope="col">Set</Th>
                <Th scope="col" className="w-20"><span className="sr-only">Actions</span></Th>
              </tr>
            </Thead>
            <tbody>
              {repositories.map((repo, index) => (
                <Tr key={`${repo.endpoint}-${index}`}>
                  <Td>{repo.name}</Td>
                  <Td className="font-mono text-label">{repo.endpoint}</Td>
                  <Td>{repo.metadata_prefix}</Td>
                  <Td>{repo.set_spec ?? "—"}</Td>
                  <Td>
                    <span className="flex gap-1">
                      <Button variant="ghost" size="sm" aria-label={`Edit ${repo.name}`} onClick={() => startEdit(index)}>
                        <Pencil size={14} aria-hidden />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Remove ${repo.name}`}
                        onClick={() => persist(repositories.filter((_, i) => i !== index))}
                      >
                        <Trash2 size={14} aria-hidden />
                      </Button>
                    </span>
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
      )}
      {editing === null ? (
        <div>
          <Button size="sm" onClick={() => startEdit("new")}>
            <Plus size={14} aria-hidden />
            Add repository
          </Button>
        </div>
      ) : (
        <form
          className="flex max-w-2xl flex-col gap-3 rounded-[var(--radius-base)] border border-border bg-surface p-4"
          onSubmit={(event) => {
            event.preventDefault();
            commitEdit();
          }}
        >
          <Field name="name" hint="Shown in the harvest form">
            <Input value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} required />
          </Field>
          <Field name="endpoint" hint="Base URL of the OAI-PMH interface">
            <Input
              type="url"
              value={draft.endpoint}
              onChange={(event) => setDraft({ ...draft, endpoint: event.target.value })}
              required
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field name="metadata_prefix">
              <Input value={draft.metadata_prefix} onChange={(event) => setDraft({ ...draft, metadata_prefix: event.target.value })} />
            </Field>
            <Field name="set_spec" hint="Optional">
              <Input value={draft.set_spec ?? ""} onChange={(event) => setDraft({ ...draft, set_spec: event.target.value === "" ? null : event.target.value })} />
            </Field>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" variant="primary" size="sm" disabled={save.isPending}>
              {save.isPending ? "Saving…" : editing === "new" ? "Add" : "Save"}
            </Button>
            <Button
              size="sm"
              onClick={() => test.mutate({ endpoint: draft.endpoint, metadata_prefix: draft.metadata_prefix })}
              disabled={test.isPending}
            >
              {test.isPending ? "Testing…" : "Test"}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>
              Cancel
            </Button>
          </div>
          {testResult !== undefined && (
            <p className={testResult.ok ? "text-label text-agree" : "text-label text-conflict"} role="status">
              {testResult.ok
                ? `Reachable as “${testResult.repository_name ?? draft.name}”, earliest datestamp ${testResult.earliest_datestamp ?? "unknown"}, granularity ${testResult.granularity ?? "unknown"}.`
                : `Test failed: ${testResult.error ?? "unknown error"}`}
            </p>
          )}
          {test.isError && <p role="alert" className="text-micro text-conflict">{errorMessage(test.error)}</p>}
          {save.isError && <p role="alert" className="text-micro text-conflict">{errorMessage(save.error)}</p>}
        </form>
      )}
    </section>
  );
}

/* ---- Canon -------------------------------------------------------------- */

type NumberName = "max_age_hours" | "rounds" | "timeout";

type NumberDrafts = Record<NumberName, string>;

function numberDrafts(canon: CanonSettings): NumberDrafts {
  return {
    max_age_hours: String(canon.max_age_hours),
    rounds: String(canon.rounds),
    timeout: String(canon.timeout),
  };
}

/** Every stored dismissal of a disagreement class, with remove. */
function CurationSection() {
  const dismissals = useDismissals();
  const remove = useDeleteDismissal();
  const [kind, setKind] = useState<string>("");
  const [pending, setPending] = useState<DismissalView | null>(null);

  if (dismissals.isError) {
    return (
      <ErrorState
        problem="The dismissals could not be loaded"
        error={dismissals.error}
        onRetry={() => void dismissals.refetch()}
      />
    );
  }
  if (dismissals.isPending) return <SkeletonRows rows={3} />;

  const rows = dismissals.data.filter((dismissal) => kind === "" || dismissal.kind === kind);

  return (
    <section aria-labelledby="curation-heading" className="flex flex-col gap-3">
      <h2 id="curation-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Curation
      </h2>
      <p className="max-w-prose text-label text-muted">
        Disagreement classes you dismissed stay hidden in the discrepancy worklist of every run, until you remove them here.
      </p>
      <Select aria-label="Kind" value={kind} onChange={(event) => setKind(event.target.value)} className="max-w-48">
        <option value="">All kinds</option>
        {CANON_KINDS.map((value) => (
          <option key={value} value={value}>
            {humanize(value)}
          </option>
        ))}
      </Select>
      <TableWrap label="Dismissed disagreement classes">
        <Table>
          <Thead>
            <Tr>
              <Th>Kind</Th>
              <Th>Field</Th>
              <Th>Level</Th>
              <Th>Scope</Th>
              <Th>Reason</Th>
              <Th>Note</Th>
              <Th>Added</Th>
              <Th />
            </Tr>
          </Thead>
          <tbody>
            {rows.map((dismissal) => (
              <Tr key={dismissal.id}>
                <Td>{humanize(dismissal.kind)}</Td>
                <Td>{humanize(dismissal.field)}</Td>
                <Td className={dismissal.level === "conflict" ? "text-conflict" : "text-minor"}>
                  {dismissal.level === "conflict" ? "Conflict" : "Minor"}
                </Td>
                <Td className="text-muted">
                  {dismissal.sources.length === 0
                    ? "Any sources"
                    : dismissal.sources.map((source) => sourceInfo(source).title).join(" + ")}
                </Td>
                <Td>{DISMISS_REASON_LABELS[dismissal.reason]}</Td>
                <Td className="text-muted">{dismissal.note ?? ""}</Td>
                <Td className="text-muted">
                  {dismissal.created_at !== null ? formatDateTime(dismissal.created_at) : ""}
                </Td>
                <Td>
                  <Button variant="ghost" size="sm" onClick={() => setPending(dismissal)}>
                    Remove
                  </Button>
                </Td>
              </Tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <Td className="text-muted">No dismissals stored.</Td>
              </tr>
            )}
          </tbody>
        </Table>
      </TableWrap>
      {remove.isError && (
        <p role="alert" className="text-micro text-conflict">
          {errorMessage(remove.error)}
        </p>
      )}
      <ConfirmDialog
        open={pending !== null}
        onCancel={() => setPending(null)}
        onConfirm={() => {
          if (pending !== null) remove.mutate(pending.id);
          setPending(null);
        }}
        title={`Remove the dismissal of ${pending !== null ? humanize(pending.field) : ""}?`}
        detail="Disagreements of this class show in the discrepancy worklist again."
        confirmLabel="Remove"
      />
    </section>
  );
}

function CanonSection({ dashboard }: { dashboard: DashboardSettings }) {
  const sources = useCanonSources();
  const [canon, setCanon] = useState<CanonSettings>(dashboard.canon);
  // Numbers are typed as text so a cleared field never turns into NaN.
  const [drafts, setDrafts] = useState<NumberDrafts>(() => numberDrafts(dashboard.canon));
  const [dirty, setDirty] = useState(false);
  const save = useUpdateDashboardSettings();

  useEffect(() => {
    if (!dirty) {
      setCanon(dashboard.canon);
      setDrafts(numberDrafts(dashboard.canon));
    }
  }, [dashboard.canon, dirty]);

  function persist(next: CanonSettings) {
    setCanon(next);
    setDirty(true);
    save.mutate(
      { ...dashboard, canon: next },
      { onSuccess: () => setDirty(false) },
    );
  }

  /** Persist a parsed number, or revert the field to the saved value. */
  function commitNumber(name: NumberName, kind: "int" | "float") {
    const text = drafts[name];
    const parsed = kind === "int" ? Number.parseInt(text, 10) : Number.parseFloat(text);
    if (Number.isFinite(parsed)) {
      if (parsed !== canon[name]) persist({ ...canon, [name]: parsed });
    } else {
      setDrafts((previous) => ({ ...previous, [name]: String(canon[name]) }));
    }
  }

  const kinds = sources.data !== undefined ? Object.keys(sources.data) : CANON_KINDS;

  return (
    <section id="canon" aria-labelledby="canon-heading" className="flex flex-col gap-3">
      <h2 id="canon-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Canon
      </h2>
      <div className="grid max-w-2xl grid-cols-3 gap-3">
        <Field name="max_age_hours" hint="0 always asks again">
          <Input
            type="number"
            step="any"
            value={drafts.max_age_hours}
            onChange={(event) => setDrafts({ ...drafts, max_age_hours: event.target.value })}
            onBlur={() => commitNumber("max_age_hours", "float")}
          />
        </Field>
        <Field name="rounds" hint="1 to 5">
          <Input
            type="number"
            min={1}
            max={5}
            value={drafts.rounds}
            onChange={(event) => setDrafts({ ...drafts, rounds: event.target.value })}
            onBlur={() => commitNumber("rounds", "int")}
          />
        </Field>
        <Field name="timeout" hint="Seconds per source">
          <Input
            type="number"
            step="any"
            value={drafts.timeout}
            onChange={(event) => setDrafts({ ...drafts, timeout: event.target.value })}
            onBlur={() => commitNumber("timeout", "float")}
          />
        </Field>
      </div>
      {sources.isError && (
        <ErrorState problem="The source list could not be loaded" error={sources.error} onRetry={() => void sources.refetch()} />
      )}
      <div className="flex max-w-2xl flex-col gap-3">
        {kinds.map((kind) => {
          const info = sources.data?.[kind];
          const available = info?.available ?? [];
          const chosen = canon.sources[kind] ?? info?.defaults ?? [];
          return (
            <Field key={kind} label={humanize(kind)} name={undefined}>
              <span className="flex flex-wrap gap-x-4 gap-y-1">
                {available.map((source) => (
                  <Checkbox
                    key={source}
                    label={sourceInfo(source).title}
                    checked={chosen.includes(source)}
                    onChange={(event) => {
                      const next = event.target.checked
                        ? [...chosen, source]
                        : chosen.filter((name) => name !== source);
                      const order = available.filter((name) => next.includes(name));
                      const withDefaults = next.length === 0
                        ? { ...canon.sources }
                        : { ...canon.sources, [kind]: order };
                      if (next.length === 0) delete withDefaults[kind];
                      persist({ ...canon, sources: withDefaults });
                    }}
                  />
                ))}
                {available.length === 0 && <span className="text-label text-muted">Loading sources…</span>}
              </span>
            </Field>
          );
        })}
      </div>
      <p className="text-micro text-muted">Unchecked sources are not asked.</p>
      {save.isError && <p role="alert" className="text-micro text-conflict">{errorMessage(save.error)}</p>}
    </section>
  );
}

/* ---- Cache -------------------------------------------------------------- */

function CacheSection() {
  const stats = useCacheStats();
  const catalog = useCatalog();
  const clear = useCacheClear();
  const [pending, setPending] = useState<
    { title: string; detail: string; request: { scope: "client" | "canon" | "all"; name?: string; resource?: string } } | null
  >(null);

  if (stats.isError) {
    return <ErrorState problem="Cache statistics could not be loaded" error={stats.error} onRetry={() => void stats.refetch()} />;
  }
  if (stats.isPending) return <SkeletonRows rows={3} />;

  const data = stats.data;
  const titles = new Map((catalog.data?.clients ?? []).map((client) => [client.module, client.title]));
  /** The client's display name, or the source's, instead of a raw module id. */
  const displayName = (name: string): string => titles.get(name) ?? sourceInfo(name).title;

  return (
    <section aria-labelledby="cache-heading" className="flex flex-col gap-3">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="cache-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
          Cache
        </h2>
        <span className="text-label text-muted">{formatBytes(data.total_bytes)} in total</span>
        <Button
          size="sm"
          onClick={() =>
            setPending({
              title: "Delete the entire cache?",
              detail: `Every bucket will be removed: ${data.buckets.length} buckets, ${formatBytes(data.total_bytes)}. Runs keep their results, but every new call asks the sources again.`,
              request: { scope: "all" },
            })
          }
        >
          Clear all
        </Button>
      </div>
      <TableWrap label="Cache buckets">
        <Table dense>
          <Thead>
            <tr>
              <Th scope="col">Scope</Th>
              <Th scope="col">Name</Th>
              <Th scope="col" className="text-right">Entities</Th>
              <Th scope="col" className="text-right">Runs</Th>
              <Th scope="col" className="text-right">Responses</Th>
              <Th scope="col" className="text-right">Size</Th>
              <Th scope="col">Oldest</Th>
              <Th scope="col">Newest</Th>
              <Th scope="col" className="w-16"><span className="sr-only">Clear</span></Th>
            </tr>
          </Thead>
          <tbody>
            {data.buckets.map((bucket) => (
              <Tr key={`${bucket.scope}-${bucket.name}-${bucket.resource ?? ""}`}>
                <Td>{bucket.scope}</Td>
                <Td className="font-mono text-label" title={bucket.name}>
                  {displayName(bucket.name)}
                  {bucket.resource !== null && <span className="text-muted">.{bucket.resource}</span>}
                </Td>
                <Td className="text-right tabular-nums">{formatNumber(bucket.entities)}</Td>
                <Td className="text-right tabular-nums">{formatNumber(bucket.runs)}</Td>
                <Td className="text-right tabular-nums">{formatNumber(bucket.http_responses)}</Td>
                <Td className="text-right tabular-nums">{formatBytes(bucket.bytes)}</Td>
                <Td className="text-label text-muted">{bucket.oldest === null ? "—" : formatDateTime(bucket.oldest)}</Td>
                <Td className="text-label text-muted">{bucket.newest === null ? "—" : formatDateTime(bucket.newest)}</Td>
                <Td>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      setPending({
                        title: `Delete the cache for ${bucket.name}?`,
                        detail: `This removes ${formatNumber(bucket.entities)} entities, ${formatNumber(bucket.runs)} runs, and ${formatNumber(bucket.http_responses)} HTTP responses (${formatBytes(bucket.bytes)}) for ${bucket.name}${bucket.resource !== null ? ` ${bucket.resource}` : ""}. New calls ask the sources again.`,
                        request: {
                          scope: bucket.scope,
                          name: bucket.name,
                          resource: bucket.resource ?? undefined,
                        },
                      })
                    }
                  >
                    Clear
                  </Button>
                </Td>
              </Tr>
            ))}
            {data.buckets.length === 0 && (
              <tr>
                <Td className="text-muted">The cache is empty.</Td>
              </tr>
            )}
          </tbody>
        </Table>
      </TableWrap>
      {clear.isError && <p role="alert" className="text-micro text-conflict">{errorMessage(clear.error)}</p>}
      {clear.data !== undefined && (
        <p role="status" className="text-micro text-agree">Removed {formatNumber(clear.data.removed)} rows.</p>
      )}
      <ConfirmDialog
        open={pending !== null}
        onCancel={() => setPending(null)}
        onConfirm={() => {
          if (pending !== null) clear.mutate(pending.request);
          setPending(null);
        }}
        title={pending?.title ?? ""}
        detail={pending?.detail ?? ""}
        confirmLabel="Delete"
      />
    </section>
  );
}

/* ---- Storage ------------------------------------------------------------ */

function StorageSection() {
  const settings = useSettings();
  const paths = settings.data?.paths;
  if (paths === undefined) return null;
  const rows: [string, string][] = [
    ["Data directory", paths.data_dir],
    ["Settings file", paths.settings_file],
    ["Cache database", paths.cache_db],
    ["Canon database", paths.canon_db],
  ];
  return (
    <section aria-labelledby="storage-heading" className="flex flex-col gap-3">
      <h2 id="storage-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Storage
      </h2>
      <p className="text-label text-muted">These paths are set when the dashboard starts; edit them on the command line.</p>
      <div className="flex max-w-2xl flex-col gap-2">
        {rows.map(([label, path]) => (
          <div key={label} className="flex items-center gap-2">
            <span className="w-36 shrink-0 text-label text-muted">{label}</span>
            <code className="min-w-0 flex-1 truncate rounded-[var(--radius-small)] bg-surface-muted px-2 py-1 font-mono text-label" title={path}>
              {path}
            </code>
            <CopyButton value={path} quiet label={`Copy ${label.toLowerCase()}`} />
          </div>
        ))}
      </div>
    </section>
  );
}
