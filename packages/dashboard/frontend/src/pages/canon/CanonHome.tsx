import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { TriangleAlert } from "lucide-react";
import { useCanonHarvest, useCanonResolve, useCanonRuns, useSettings } from "../../api/hooks";
import { errorMessage } from "../../api/client";
import type { CanonKind } from "../../api/types";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Field } from "../../components/Field";
import { Input } from "../../components/Input";
import { RelativeTime } from "../../components/RelativeTime";
import { Select } from "../../components/Select";
import { Textarea } from "../../components/Textarea";
import { EmptyState } from "../../components/EmptyState";
import { KINDS, KIND_EXAMPLES, KIND_ID_HINTS, parseIdentifiers } from "../../lib/canon";

/** Canon home: resolve identifiers into entities, harvest a repository, and reopen recent runs. */
export default function CanonHome() {
  return (
    <div className="flex flex-col gap-8 xl:flex-row xl:gap-12">
      <h1 className="sr-only">Canon</h1>
      <div className="flex w-full flex-col gap-8 xl:max-w-[36rem]">
        <ResolveForm />
        <HarvestForm />
      </div>
      <RecentRuns />
    </div>
  );
}

/* ---- Resolve form ------------------------------------------------------ */

function ResolveForm() {
  const navigate = useNavigate();
  const resolve = useCanonResolve();
  const settings = useSettings();
  const [kind, setKind] = useState<CanonKind>("work");
  const [text, setText] = useState("");
  const [refresh, setRefresh] = useState(false);

  const parsed = useMemo(() => parseIdentifiers(text), [text]);
  const valid = parsed.ids.length >= 1 && parsed.ids.length <= 500;
  const maxAge = settings.data?.dashboard.canon.max_age_hours;

  function submit(event: React.FormEvent) {
    event.preventDefault();
    resolve.mutate(
      { kind, ids: parsed.ids, refresh },
      { onSuccess: (started) => void navigate(`/canon/runs/${started.canon_run_id}`, { state: { jobId: started.job_id } }) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <h2 className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Resolve records
      </h2>
      <Field label="Kind">
        <SegmentedControl
          label="Entity kind"
          options={KINDS}
          value={kind}
          onChange={(id) => setKind(id as CanonKind)}
        />
      </Field>
      <p className="-mt-2 text-micro text-muted">{KIND_ID_HINTS[kind]}</p>
      <Field
        label="Identifiers"
        aside={
          <button
            type="button"
            className="cursor-pointer text-micro text-accent-text hover:underline"
            onClick={() => setText(KIND_EXAMPLES[kind].join("\n"))}
          >
            Example
          </button>
        }
        hint={
          parsed.ids.length === 0
            ? "One per line, or separated by commas."
            : `${parsed.ids.length} identifier${parsed.ids.length === 1 ? "" : "s"}${
                parsed.duplicatesRemoved > 0 ? `; ${parsed.duplicatesRemoved} duplicate${parsed.duplicatesRemoved === 1 ? "" : "s"} removed` : ""
              }`
        }
        error={
          parsed.ids.length > 500 ? "Resolve at most 500 identifiers at once." : resolve.isError ? errorMessage(resolve.error) : undefined
        }
      >
        <Textarea
          rows={6}
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder={KIND_EXAMPLES[kind].join("\n")}
          aria-invalid={parsed.ids.length > 500}
        />
      </Field>
      <Checkbox label="Ask every source again" checked={refresh} onChange={(event) => setRefresh(event.target.checked)} />
      {maxAge !== undefined && (
        <p className="-mt-2 text-micro text-muted">
          Otherwise answers stored in the last {maxAge} hour{maxAge === 1 ? "" : "s"} are reused.
        </p>
      )}
      <div>
        <Button type="submit" variant="primary" disabled={!valid || resolve.isPending}>
          Resolve
        </Button>
      </div>
    </form>
  );
}

/** Radio group drawn as one segmented control; arrow keys move the choice. */
function SegmentedControl({
  options,
  value,
  onChange,
  label,
}: {
  options: { id: string; label: string }[];
  value: string;
  onChange: (id: string) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex w-fit overflow-hidden rounded-[var(--radius-base)] border border-border">
      {options.map((option) => {
        const selected = option.id === value;
        return (
          <label
            key={option.id}
            className={`cursor-pointer px-3 py-1.5 text-label font-medium select-none ${
              selected ? "bg-accent text-on-accent" : "bg-surface text-text hover:bg-surface-muted"
            } has-focus-visible:outline-2 has-focus-visible:-outline-offset-2 has-focus-visible:outline-accent`}
          >
            <input
              type="radio"
              name="canon-kind"
              value={option.id}
              checked={selected}
              onChange={() => onChange(option.id)}
              className="sr-only"
            />
            {option.label}
          </label>
        );
      })}
    </div>
  );
}

/* ---- Harvest form ------------------------------------------------------ */

function HarvestForm() {
  const navigate = useNavigate();
  const settings = useSettings();
  const harvest = useCanonHarvest();
  const repositories = settings.data?.dashboard.oai_repositories ?? [];
  const [endpoint, setEndpoint] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [until, setUntil] = useState("");
  const [limit, setLimit] = useState("50");
  const [enrich, setEnrich] = useState(true);

  const selected = repositories.find((repository) => repository.endpoint === endpoint) ?? repositories[0];

  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (selected === undefined) return;
    harvest.mutate(
      {
        endpoint: selected.endpoint,
        metadata_prefix: selected.metadata_prefix,
        set_spec: selected.set_spec ?? null,
        from_date: fromDate === "" ? null : fromDate,
        until: until === "" ? null : until,
        limit: Number(limit) || 50,
        enrich,
        refresh: false,
      },
      { onSuccess: (started) => void navigate(`/canon/runs/${started.canon_run_id}`, { state: { jobId: started.job_id } }) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <h2 className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Harvest a repository
      </h2>
      {repositories.length === 0 ? (
        <p className="text-label text-muted">
          No OAI-PMH repository is configured.{" "}
          <Link to="/settings#oai" className="text-accent-text hover:underline">
            Add a repository
          </Link>{" "}
          to harvest its records into canon.
        </p>
      ) : (
        <>
          <Field label="Repository">
            <Select value={selected?.endpoint ?? ""} onChange={(event) => setEndpoint(event.target.value)}>
              {repositories.map((repository) => (
                <option key={repository.endpoint} value={repository.endpoint}>
                  {repository.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="From date">
              <Input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} />
            </Field>
            <Field label="Until date">
              <Input type="date" value={until} onChange={(event) => setUntil(event.target.value)} />
            </Field>
          </div>
          <Field label="Limit" hint="Maximum number of records to harvest.">
            <Input
              type="number"
              min={1}
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              className="max-w-32"
            />
          </Field>
          <Checkbox label="Look up each record in the other sources" checked={enrich} onChange={(event) => setEnrich(event.target.checked)} />
          {harvest.isError && (
            <p role="alert" className="text-micro text-conflict">
              {errorMessage(harvest.error)}
            </p>
          )}
          <div>
            <Button type="submit" variant="primary" disabled={harvest.isPending}>
              Harvest
            </Button>
          </div>
        </>
      )}
    </form>
  );
}

/* ---- Recent runs ------------------------------------------------------- */

function RecentRuns() {
  const runs = useCanonRuns();
  const recent = runs.data?.pages[0]?.slice(0, 8) ?? [];

  return (
    <section className="flex min-w-0 flex-1 flex-col gap-2">
      <h2 className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
        Recent runs
      </h2>
      {recent.length === 0 && !runs.isPending ? (
        <EmptyState message="No canon runs yet. Resolve an identifier or harvest a repository and the run appears here." />
      ) : (
        <ul className="flex flex-col">
          {recent.map((run) => (
            <li key={run.id} className="border-b border-border last:border-b-0">
              <Link
                to={`/canon/runs/${run.id}`}
                className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 px-1 py-1.5 text-label hover:bg-surface-muted"
              >
                <span className="min-w-0 flex-1 truncate font-medium">{run.label}</span>
                <span className="text-muted">{run.kind}</span>
                <span className="tabular-nums text-muted">
                  {run.entity_count} entit{run.entity_count === 1 ? "y" : "ies"}
                </span>
                {run.conflict_count > 0 ? (
                  <span className="inline-flex items-center gap-1 text-conflict">
                    <TriangleAlert size={12} aria-hidden />
                    {run.conflict_count} conflict{run.conflict_count === 1 ? "" : "s"}
                  </span>
                ) : (
                  <span className="sr-only">No conflicts</span>
                )}
                <span className="w-16 text-right text-muted">
                  <RelativeTime date={run.started_at} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Link to="/history?tab=canon" className="px-1 text-label text-accent-text hover:underline">
        All runs
      </Link>
    </section>
  );
}
