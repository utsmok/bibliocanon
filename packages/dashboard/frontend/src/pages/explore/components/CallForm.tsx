import { Loader2 } from "lucide-react";
import type { ClientSpec } from "../../../api/types";
import { Button } from "../../../components/Button";
import { Checkbox } from "../../../components/Checkbox";
import { Disclosure } from "../../../components/Disclosure";
import { Field } from "../../../components/Field";
import { Input } from "../../../components/Input";
import { Select } from "../../../components/Select";
import type { Selection, FormValues } from "../../../lib/params";
import { ParamField } from "./ParamField";
import type { ClientPreset } from "../presets";

/** Pseudo-resource value for the methods that live on the client itself. */
export const CLIENT_METHODS = "__client__";

export interface CacheControls {
  refresh: boolean;
  /** Raw input of "reuse stored results younger than N hours". */
  maxAge: string;
}

interface CallFormProps {
  client: ClientSpec;
  selection: Selection;
  values: FormValues;
  errors: Record<string, string>;
  cache: CacheControls;
  /** One-click example calls for this client. */
  presets: ClientPreset[];
  running: boolean;
  onSelectionChange: (next: { resource?: string | null; method?: string }) => void;
  onApplyPreset: (preset: ClientPreset) => void;
  onValueChange: (name: string, value: string) => void;
  onCacheChange: (cache: CacheControls) => void;
  onRun: () => void;
}

/** The middle pane: resource, method, generated parameters, cache controls. */
export function CallForm({
  client,
  selection,
  values,
  errors,
  cache,
  presets,
  running,
  onSelectionChange,
  onApplyPreset,
  onValueChange,
  onCacheChange,
  onRun,
}: CallFormProps) {
  const methods =
    selection.resource === null
      ? client.client_methods
      : (client.resources.find((resource) => resource.name === selection.resource)?.methods ?? []);
  const method = methods.find((entry) => entry.name === selection.method);
  const resource = client.resources.find((entry) => entry.name === selection.resource);
  const shownPresets = presets.filter(
    (preset) =>
      preset.method !== null &&
      !(preset.method === selection.method &&
        (preset.resource ?? null) === selection.resource &&
        JSON.stringify(preset.args) === JSON.stringify(selection.args)),
  );

  return (
    <form
      id="explore-form"
      aria-label={`Run a ${client.title} method`}
      className="flex min-w-0 flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        onRun();
      }}
      onKeyDown={(event) => {
        if (event.ctrlKey && event.key === "Enter") {
          event.preventDefault();
          onRun();
        }
      }}
    >
      <div className="flex flex-col gap-0.5">
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="font-[family-name:var(--font-display)] text-title font-semibold tracking-[-0.025em]">
            {client.title}
          </h2>
          <a
            href={client.docs_url}
            target="_blank"
            rel="noreferrer"
            className="text-label text-accent-text hover:underline"
          >
            Docs
          </a>
        </div>
        {client.base_url !== null && client.base_url !== undefined && (
          <p className="font-mono text-micro text-muted">{client.base_url}</p>
        )}
        {client.doc !== null && client.doc !== undefined && (
          <p className="text-label text-muted">{client.doc.split(/\n\n+/)[0]}</p>
        )}
      </div>

      {shownPresets.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-label text-muted">Try:</span>
          {shownPresets.map((preset, index) => (
            <Button
              key={`${preset.label}-${index}`}
              variant="secondary"
              size="sm"
              type="button"
              onClick={() => onApplyPreset(preset)}
            >
              {preset.label}
            </Button>
          ))}
        </div>
      )}

      <Field label="Resource" name="resource">
        <Select
          value={selection.resource ?? CLIENT_METHODS}
          onChange={(event) => {
            const value = event.target.value;
            onSelectionChange({ resource: value === CLIENT_METHODS ? null : value });
          }}
        >
          {client.resources.map((entry) => (
            <option key={entry.name} value={entry.name}>
              {entry.name}
            </option>
          ))}
          {client.client_methods.length > 0 && (
            <optgroup label="Client methods">
              <option value={CLIENT_METHODS}>Client methods</option>
            </optgroup>
          )}
        </Select>
      </Field>

      {resource?.doc && <p className="text-label text-muted">{resource.doc.split(/\n\n+/)[0]}</p>}

      {methods.length > 0 && (
        <Field label="Method" name="method">
          <div role="group" aria-label="Method" className="flex flex-wrap gap-1">
            {methods.map((entry) => {
              const active = entry.name === selection.method;
              return (
                <button
                  key={entry.name}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onSelectionChange({ method: entry.name })}
                  className={`cursor-pointer rounded-[var(--radius-base)] border px-2 py-1 font-mono text-label ${
                    active
                      ? "border-accent bg-accent text-on-accent"
                      : "border-border bg-surface text-text hover:bg-surface-muted"
                  }`}
                >
                  {entry.name}
                </button>
              );
            })}
          </div>
        </Field>
      )}

      {method?.doc && <MethodDoc doc={method.doc} />}
      {method?.cacheable_per_entity && (
        <p className="text-micro text-muted">
          Stored records are reused per id; only missing ids are requested.
        </p>
      )}

      <div className="flex flex-col gap-3">
        {method?.params.map((param) => (
          <ParamField
            key={param.name}
            param={param}
            value={values[param.name] ?? ""}
            error={errors[param.name]}
            onChange={(value) => onValueChange(param.name, value)}
          />
        ))}
        {method !== undefined && method.params.length === 0 && (
          <p className="text-label text-muted">This method takes no parameters.</p>
        )}
      </div>

      <fieldset className="flex flex-col gap-2 border-t border-border pt-3">
        <legend className="text-label font-medium text-text">Cache</legend>
        <Field label="Reuse stored results younger than" name="max_age_hours" aside="hours">
          <Input
            type="number"
            inputMode="numeric"
            min={0}
            step="any"
            value={cache.maxAge}
            className="w-28"
            onChange={(event) => onCacheChange({ ...cache, maxAge: event.target.value })}
          />
        </Field>
        <Checkbox
          label="Ask the source again"
          checked={cache.refresh}
          onChange={(event) => onCacheChange({ ...cache, refresh: event.target.checked })}
        />
      </fieldset>

      <Button variant="primary" type="submit" disabled={running} className="w-28">
        {running ? (
          <>
            <Loader2 size={14} className="animate-spin" aria-hidden />
            Running
          </>
        ) : (
          "Run"
        )}
      </Button>
    </form>
  );
}

function MethodDoc({ doc }: { doc: string }) {
  const [first, ...rest] = doc.split(/\n\n+/);
  return (
    <div className="flex flex-col gap-1">
      <p className="text-label text-muted">{first}</p>
      {rest.length > 0 && (
        <Disclosure summary="More">
          {rest.map((paragraph, index) => (
            <p key={index} className="pb-1 text-label text-muted">
              {paragraph}
            </p>
          ))}
        </Disclosure>
      )}
    </div>
  );
}
