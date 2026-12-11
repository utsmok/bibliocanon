import { useEffect, useMemo, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { errorMessage } from "../../api/client";
import {
  useCanonSources,
  useCacheClear,
  useCacheStats,
  useCatalog,
  useOaiTest,
  useSettings,
  useUpdateClientSettings,
  useUpdateDashboardSettings,
} from "../../api/hooks";
import type {
  CanonSettings,
  DashboardSettings,
  OaiRepository,
  SettingField,
  SettingValue,
} from "../../api/types";
import { formatBytes, formatDateTime, formatNumber, humanize } from "../../lib/format";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Disclosure } from "../../components/Disclosure";
import { CopyButton } from "../../components/CopyButton";
import { ErrorState } from "../../components/ErrorState";
import { Field } from "../../components/Field";
import { Input } from "../../components/Input";
import { Select } from "../../components/Select";
import { SkeletonRows } from "../../components/Skeleton";
import { Table, TableWrap, Td, Th, Thead, Tr } from "../../components/DataTable";
import { Textarea } from "../../components/Textarea";

const CANON_KINDS = ["work", "person", "organization", "venue", "project"] as const;

/** Settings: clients, OAI-PMH repositories, canon options, cache, storage. */
export default function Settings() {
  const settings = useSettings();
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
        <>
          <ClientsSection settings={settings.data} />
          <OaiSection dashboard={settings.data.dashboard} />
          <CanonSection dashboard={settings.data.dashboard} />
          <CacheSection />
          <StorageSection />
        </>
      )}
    </section>
  );
}

/* ---- Clients ----------------------------------------------------------- */

function ClientsSection({ settings }: { settings: { clients: { module: string; values: SettingValue[] }[] } }) {
  const catalog = useCatalog();
  const [query, setQuery] = useState("");
  const valuesByModule = useMemo(() => {
    const map = new Map<string, SettingValue[]>();
    for (const client of settings.clients) map.set(client.module, client.values);
    return map;
  }, [settings.clients]);

  if (catalog.isError) {
    return <ErrorState problem="The client catalog could not be loaded" error={catalog.error} onRetry={() => void catalog.refetch()} />;
  }
  if (catalog.isPending) return <SkeletonRows rows={3} />;

  const needle = query.trim().toLowerCase();
  const clients = catalog.data.clients.filter(
    (client) =>
      needle.length === 0 ||
      client.title.toLowerCase().includes(needle) ||
      client.module.toLowerCase().includes(needle),
  );

  return (
    <section aria-labelledby="clients-heading" className="flex flex-col gap-3">
      <h2 id="clients-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Clients
      </h2>
      <Input
        type="search"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Filter clients by name"
        aria-label="Filter clients"
        className="max-w-sm"
      />
      <div className="flex flex-col gap-1">
        {clients.length === 0 && <p className="text-label text-muted">No client matches “{query}”.</p>}
        {clients.map((client) => (
          <Disclosure key={client.module} summary={<span>{client.title} <span className="font-mono text-micro text-muted">{client.module}</span></span>}>
            <ClientForm
              key={client.module}
              module={client.module}
              fields={client.settings}
              values={valuesByModule.get(client.module) ?? []}
            />
          </Disclosure>
        ))}
      </div>
    </section>
  );
}

interface Draft {
  /** Undefined: unchanged. Null: remove the saved value. */
  [name: string]: unknown;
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

  // Fresh values from the server reset the draft.
  useEffect(() => {
    setDraft({});
    setSaved(false);
  }, [values]);

  if (fields.length === 0) {
    return <p className="px-4 pb-2 text-label text-muted">This client has no settings.</p>;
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
        return (
          <Field
            key={field.name}
            name={field.name}
            hint={
              [
                current?.hint !== undefined && current.hint !== null ? `Stored value ends on ${current.hint}` : null,
                field.doc,
              ]
                .filter((part) => part !== null)
                .join(" · ") || undefined
            }
            aside={current !== undefined && current.origin !== "default" && <OriginBadge origin={current.origin} />}
          >
            <SettingInput
              field={field}
              value={draftValue === undefined ? current?.value ?? null : draftValue}
              secret={field.secret}
              onChange={(next) => setDraft((previous) => ({ ...previous, [field.name]: next }))}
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

function SettingInput({
  field,
  value,
  secret,
  onChange,
}: {
  field: SettingField;
  value: unknown;
  secret: boolean;
  onChange: (value: unknown) => void;
}) {
  if (secret) {
    // An empty field means "leave as is"; typing replaces the stored secret.
    return (
      <Input
        type="password"
        autoComplete="new-password"
        placeholder={value === null || value === undefined ? "Not set" : "Replace stored value"}
        onChange={(event) => onChange(event.target.value === "" ? undefined : event.target.value)}
      />
    );
  }
  switch (field.type) {
    case "boolean":
      return (
        <Checkbox
          label={humanize(field.name)}
          checked={value === true}
          onChange={(event) => onChange(event.target.checked)}
        />
      );
    case "integer":
    case "number":
      return (
        <Input
          type="number"
          value={value === null || value === undefined ? "" : String(value)}
          onChange={(event) =>
            onChange(event.target.value === "" ? null : field.type === "integer" ? Number.parseInt(event.target.value, 10) : Number.parseFloat(event.target.value))
          }
        />
      );
    case "enum":
      return (
        <Select value={value === null || value === undefined ? "" : String(value)} onChange={(event) => onChange(event.target.value === "" ? null : event.target.value)}>
          <option value="">Not set</option>
        </Select>
      );
    case "string_list":
      return (
        <Textarea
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
          type="date"
          value={typeof value === "string" && value.length > 0 ? value : ""}
          onChange={(event) => onChange(event.target.value === "" ? null : event.target.value)}
        />
      );
    default:
      return (
        <Input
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
    <section aria-labelledby="oai-heading" className="flex flex-col gap-3">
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
              onClick={() => void test.mutateAsync({ endpoint: draft.endpoint, metadata_prefix: draft.metadata_prefix })}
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

function CanonSection({ dashboard }: { dashboard: DashboardSettings }) {
  const sources = useCanonSources();
  const [canon, setCanon] = useState<CanonSettings>(dashboard.canon);
  const [dirty, setDirty] = useState(false);
  const save = useUpdateDashboardSettings();

  useEffect(() => {
    if (!dirty) setCanon(dashboard.canon);
  }, [dashboard.canon, dirty]);

  function persist(next: CanonSettings) {
    setCanon(next);
    setDirty(true);
    save.mutate(
      { ...dashboard, canon: next },
      { onSuccess: () => setDirty(false) },
    );
  }

  const kinds = sources.data !== undefined ? Object.keys(sources.data) : CANON_KINDS;

  return (
    <section aria-labelledby="canon-heading" className="flex flex-col gap-3">
      <h2 id="canon-heading" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Canon
      </h2>
      <div className="grid max-w-2xl grid-cols-3 gap-3">
        <Field name="max_age_hours" hint="0 always asks again">
          <Input
            type="number"
            step="any"
            value={canon.max_age_hours}
            onChange={(event) => setCanon({ ...canon, max_age_hours: Number.parseFloat(event.target.value) })}
            onBlur={() => persist(canon)}
          />
        </Field>
        <Field name="rounds" hint="1 to 5">
          <Input
            type="number"
            min={1}
            max={5}
            value={canon.rounds}
            onChange={(event) => setCanon({ ...canon, rounds: Number.parseInt(event.target.value, 10) })}
            onBlur={() => persist(canon)}
          />
        </Field>
        <Field name="timeout" hint="Seconds per source">
          <Input
            type="number"
            step="any"
            value={canon.timeout}
            onChange={(event) => setCanon({ ...canon, timeout: Number.parseFloat(event.target.value) })}
            onBlur={() => persist(canon)}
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
                    label={source}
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
  const clear = useCacheClear();
  const [pending, setPending] = useState<
    { title: string; detail: string; request: { scope: "client" | "canon" | "all"; name?: string; resource?: string } } | null
  >(null);

  if (stats.isError) {
    return <ErrorState problem="Cache statistics could not be loaded" error={stats.error} onRetry={() => void stats.refetch()} />;
  }
  if (stats.isPending) return <SkeletonRows rows={3} />;

  const data = stats.data;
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
                <Td className="font-mono text-label">
                  {bucket.name}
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
