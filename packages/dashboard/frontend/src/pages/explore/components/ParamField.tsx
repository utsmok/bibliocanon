import { Field } from "../../../components/Field";
import { Input } from "../../../components/Input";
import { Select } from "../../../components/Select";
import { Textarea } from "../../../components/Textarea";
import { humanize } from "../../../lib/format";
import { defaultHintFor, inputKindFor, placeholderFor } from "../../../lib/params";
import { jsonSchemaLabel } from "../api";
import type { ParamSpec } from "../../../api/types";

interface ParamFieldProps {
  param: ParamSpec;
  value: string;
  error?: string;
  onChange: (value: string) => void;
}

/**
 * One form control for one MethodSpec parameter, chosen by ParamType.
 * The raw value is always a string; the empty string means unset, so
 * booleans are a three-state select: client default, on, or off.
 */
export function ParamField({ param, value, error, onChange }: ParamFieldProps) {
  const invalid = error !== undefined;
  const kind = inputKindFor(param);
  const control = (() => {
    switch (kind) {
      case "text":
        return (
          <Input
            type="text"
            value={value}
            placeholder={placeholderFor(param)}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            aria-invalid={invalid || undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        );
      case "integer":
        return (
          <Input
            type="text"
            inputMode="numeric"
            value={value}
            placeholder={placeholderFor(param)}
            autoComplete="off"
            aria-invalid={invalid || undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        );
      case "number":
        return (
          <Input
            type="text"
            inputMode="decimal"
            value={value}
            placeholder={placeholderFor(param)}
            autoComplete="off"
            aria-invalid={invalid || undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        );
      case "date":
        return (
          <Input
            type="date"
            value={value}
            aria-invalid={invalid || undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        );
      case "boolean":
        return (
          <Select
            value={value}
            aria-invalid={invalid || undefined}
            onChange={(event) => onChange(event.target.value)}
          >
            <option value="">Client default</option>
            <option value="true">On</option>
            <option value="false">Off</option>
          </Select>
        );
      case "enum": {
        const known = param.choices.includes(value);
        return (
          <Select value={value} aria-invalid={invalid || undefined} onChange={(event) => onChange(event.target.value)}>
            <option value="">Any</option>
            {!known && value !== "" && <option value={value}>{value}</option>}
            {param.choices.map((choice) => (
              <option key={choice} value={choice}>
                {choice}
              </option>
            ))}
          </Select>
        );
      }
      case "list":
        return (
          <Textarea
            value={value}
            rows={3}
            placeholder={placeholderFor(param)}
            aria-invalid={invalid || undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        );
      case "json":
        return (
          <Textarea
            value={value}
            rows={3}
            placeholder={placeholderFor(param)}
            aria-invalid={invalid || undefined}
            onChange={(event) => onChange(event.target.value)}
          />
        );
    }
  })();

  return (
    <Field
      label={humanize(param.name)}
      name={param.name}
      hint={paramHint(param, countValues(value)) ?? undefined}
      error={error}
      aside={param.required ? "Required" : undefined}
    >
      {control}
    </Field>
  );
}

/**
 * The hint under one parameter's control: its doc, plus what the control
 * itself needs to say (one per line, the JSON type, the default).
 */
export function paramHint(param: ParamSpec, valueCount: string): string | null {
  switch (inputKindFor(param)) {
    case "list":
      return joinParts(param.doc, "One value per line.", valueCount);
    case "json": {
      const label = jsonSchemaLabel(param.json_schema);
      return joinParts(param.doc, label !== null ? `Type: ${label}.` : "Enter JSON.");
    }
    default:
      return param.doc ?? defaultHintFor(param);
  }
}

/** Join the defined parts with a separator dot. */
function joinParts(...parts: (string | null | undefined)[]): string | null {
  const kept = parts.filter((part) => part !== null && part !== undefined && part !== "");
  return kept.length === 0 ? null : kept.join(" · ");
}

function countValues(value: string): string {
  const lines = value.split("\n").filter((line) => line.trim().length > 0);
  return lines.length === 1 ? "1 value" : `${lines.length} values`;
}
