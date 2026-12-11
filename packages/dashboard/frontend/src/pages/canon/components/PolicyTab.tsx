import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import { useCanonPolicy, useWhatIf } from "../../../api/hooks";
import { errorMessage } from "../../../api/client";
import type { CanonKind, CanonRunDetail, PolicyChange } from "../../../api/types";
import { groupChanges } from "../../../lib/curation";
import { humanize } from "../../../lib/format";
import { sourceInfo } from "../../../lib/sources";
import { Button } from "../../../components/Button";
import { Checkbox } from "../../../components/Checkbox";
import { Disclosure } from "../../../components/Disclosure";
import { ErrorState } from "../../../components/ErrorState";
import { FieldValue } from "../../../components/FieldValue";
import { Skeleton } from "../../../components/Skeleton";
import { SourceMark } from "../../../components/SourceMark";
import { EmptyState } from "../../../components/EmptyState";

interface PolicyTabProps {
  run: CanonRunDetail;
}

/**
 * The what-if workbench: reorder the kind's sources, bar sources from
 * donating values, and filter by data license; "Preview changes" fuses the
 * run's stored records under that policy and lists what would differ.
 */
export function PolicyTab({ run }: PolicyTabProps) {
  const policy = useCanonPolicy(run.kind);
  const whatIf = useWhatIf(run.id);

  // The draft policy starts as the stored default and stays editable
  // after that; a reload of the policy query never overwrites edits.
  const [order, setOrder] = useState<string[] | null>(null);
  const [comparisonOnly, setComparisonOnly] = useState<Set<string>>(new Set());
  const [licenses, setLicenses] = useState<Set<string>>(new Set());
  const [initialized, setInitialized] = useState(false);

  useEffect(() => {
    if (policy.data !== undefined && !initialized) {
      setOrder([...policy.data.order]);
      setComparisonOnly(new Set(policy.data.comparison_only));
      setLicenses(new Set(policy.data.allowed_licenses));
      setInitialized(true);
    }
  }, [policy.data, initialized]);

  if (policy.isError) {
    return <ErrorState problem="The policy could not be loaded" error={policy.error} onRetry={() => void policy.refetch()} />;
  }
  if (policy.isPending || policy.data === undefined) {
    return <Skeleton className="h-64 w-full" />;
  }

  const sourcesByLicense = new Map(policy.data.sources.map((source) => [source.name, source]));
  const currentOrder = order ?? [...policy.data.order];
  const licenseSet = [...new Set(policy.data.sources.map((source) => source.license).filter((license) => license !== null))];
  const licensing = licenses.size > 0;

  function move(source: string, target: number) {
    setOrder((previous) => {
      const next = [...(previous ?? [...policy.data!.order])];
      const from = next.indexOf(source);
      if (from === -1) return next;
      const clamped = Math.max(0, Math.min(next.length - 1, target));
      next.splice(from, 1);
      next.splice(clamped, 0, source);
      return next;
    });
  }

  function toggleSource(set: Set<string>, source: string): Set<string> {
    const next = new Set(set);
    if (next.has(source)) next.delete(source);
    else next.add(source);
    return next;
  }

  function preview() {
    const change: PolicyChange = {
      kinds: { [run.kind as CanonKind]: currentOrder },
      fields: {},
      comparison_only: [...comparisonOnly],
      allowed_licenses: [...licenses],
    };
    whatIf.mutate(change);
  }

  const barred = (source: string): string | null => {
    if (comparisonOnly.has(source)) return "Compare only: fusion never picks this source's values.";
    if (licensing) {
      const license = sourcesByLicense.get(source)?.license ?? null;
      if (license === null || !licenses.has(license)) return "License not allowed: fusion never picks this source's values.";
    }
    return null;
  };

  const previewGroups = whatIf.data !== undefined ? groupChanges(whatIf.data.changes) : [];

  return (
    <div className="flex flex-col gap-4">
      <p className="max-w-prose text-label text-muted">
        A policy change never rewrites a run: it re-fuses the stored records and shows what would differ. Nothing here changes stored data.
      </p>

      <section aria-labelledby="policy-order" className="flex flex-col gap-2">
        <h2 id="policy-order" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
          Source order for {humanize(run.kind)}
        </h2>
        <ol className="flex flex-col">
          {currentOrder.map((source, index) => {
            const note = barred(source);
            return (
              <li
                key={source}
                data-source={source}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border py-1.5 text-label"
              >
                <span className="w-5 text-right tabular-nums text-muted">{index + 1}</span>
                <SourceMark source={source} state={note === null ? "agree" : "absent"} />
                <span className={`min-w-32 font-medium ${note !== null ? "text-muted" : ""}`}>
                  {sourceInfo(source).title}
                </span>
                <span className="text-micro text-muted">
                  {sourcesByLicense.get(source)?.license ?? "no documented license"}
                </span>
                <Checkbox
                  label="Compare only"
                  checked={comparisonOnly.has(source)}
                  onChange={() => setComparisonOnly((previous) => toggleSource(previous, source))}
                />
                {note !== null && <span className="text-micro text-minor">{note}</span>}
                <span className="ml-auto flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={`Move ${sourceInfo(source).title} up`}
                    disabled={index === 0}
                    onClick={() => move(source, index - 1)}
                    className="flex h-7 w-7 items-center justify-center rounded-[var(--radius-base)] border border-border hover:bg-surface-muted disabled:opacity-30"
                  >
                    <ArrowUp size={13} aria-hidden />
                  </button>
                  <button
                    type="button"
                    aria-label={`Move ${sourceInfo(source).title} down`}
                    disabled={index === currentOrder.length - 1}
                    onClick={() => move(source, index + 1)}
                    className="flex h-7 w-7 items-center justify-center rounded-[var(--radius-base)] border border-border hover:bg-surface-muted disabled:opacity-30"
                  >
                    <ArrowDown size={13} aria-hidden />
                  </button>
                </span>
              </li>
            );
          })}
        </ol>
      </section>

      <section aria-labelledby="policy-licenses" className="flex flex-col gap-2">
        <h2 id="policy-licenses" className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
          Allowed licenses
        </h2>
        <p className="max-w-prose text-label text-muted">
          With no license selected, every source may donate values. Selecting licenses bars sources without one of them.
        </p>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {licenseSet.map((license) => (
            <Checkbox
              key={license}
              label={license}
              checked={licenses.has(license)}
              onChange={() => setLicenses((previous) => toggleSource(previous, license))}
            />
          ))}
        </div>
      </section>

      <div className="flex flex-wrap items-center gap-3">
        <Button variant="primary" onClick={preview} disabled={whatIf.isPending}>
          Preview changes
        </Button>
        <span className="text-label text-muted">
          {whatIf.data !== undefined
            ? whatIf.data.changes.length === 0
              ? ""
              : `${whatIf.data.changed_entities} of ${whatIf.data.entity_count} entities would change ${whatIf.data.changes.length} values.`
            : "The preview compares this run's records under the edited policy."}
        </span>
        {whatIf.isError && (
          <span role="alert" className="text-micro text-conflict">
            {errorMessage(whatIf.error)}
          </span>
        )}
      </div>

      {whatIf.data !== undefined &&
        (whatIf.data.changes.length === 0 ? (
          <EmptyState message="No field would change." />
        ) : (
          <section aria-label="Previewed changes" className="flex flex-col">
            {previewGroups.map((group) => {
              const entity = run.entities.find((row) => row.canonical_id === group.canonical_id);
              return (
                <Disclosure
                  key={group.canonical_id}
                  defaultOpen={previewGroups.length <= 3}
                  summary={
                    <span>
                      {entity?.label ?? group.canonical_id}
                      <span className="ml-2 text-muted">{group.changes.length} fields</span>
                    </span>
                  }
                >
                  <div className="flex flex-col">
                    {group.changes.map((change) => (
                      <div
                        key={`${change.field}:${JSON.stringify(change.before)}`}
                        className="grid min-w-[32rem] grid-cols-[10rem_minmax(10rem,1fr)_minmax(10rem,1fr)_minmax(12rem,1fr)] items-start gap-x-3 border-b border-border py-1.5 text-label"
                      >
                        <span className="font-medium">{humanize(change.field)}</span>
                        <span className="min-w-0">
                          <FieldValue value={change.before} name={change.field} />
                          <span className="block text-micro text-muted">{change.before_sources.map((source) => sourceInfo(source).title).join(", ")}</span>
                        </span>
                        <span className="min-w-0">
                          <FieldValue value={change.after} name={change.field} />
                          <span className="block text-micro text-muted">{change.after_sources.map((source) => sourceInfo(source).title).join(", ")}</span>
                        </span>
                        <span className="text-micro text-muted">
                          {change.before_sources[0] === change.after_sources[0]
                            ? "Same source"
                            : `${sourceInfo(change.before_sources[0] ?? "").title} → ${sourceInfo(change.after_sources[0] ?? "").title}`}
                        </span>
                      </div>
                    ))}
                  </div>
                </Disclosure>
              );
            })}
          </section>
        ))}
    </div>
  );
}
