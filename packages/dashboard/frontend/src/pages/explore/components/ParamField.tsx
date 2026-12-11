import { Field } from "../../../components/Field";
import { Input } from "../../../components/Input";
import { Select } from "../../../components/Select";
import { Textarea } from "../../../components/Textarea";
import { Checkbox } from "../../../components/Checkbox";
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
 * The raw value is always a string; the empty string means unset.
 */
export function ParamField({ param, value, error, onChange }: ParamFieldProps) {
  const invalid = error !== undefined;
  const control = (() => {
    switch (inputKindFor(param)) {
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
          <Checkbox
            label="On"
            checked={value === "true"}
            onChange={(event) => onChange(event.target.checked ? "true" : "false")}
          />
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
          <div className="flex flex-col gap-0.5">
            <Textarea
              value={value}
              rows={3}
              placeholder={placeholderFor(param)}
              aria-invalid={invalid || undefined}
              aria-label={humanize(param.name)}
              onChange={(event) => onChange(event.target.value)}
            />
            <span className="text-micro text-muted">{countValues(value)}</span>
          </div>
        );
      case "json":
        return (
          <Textarea
            value={value}
            rows={3}
            placeholder={placeholderFor(param)}
            aria-invalid={invalid || undefined}
            aria-label={humanize(param.name)}
            onChange={(event) => onChange(event.target.value)}
          />
        );
    }
  })();

  const listHint =
    inputKindFor(param) === "list" && param.doc ? `${param.doc} One value per line.` : param.doc;
  const jsonLabel = jsonSchemaLabel(param.json_schema);
  const jsonHint =
    inputKindFor(param) === "json"
      ? [param.doc, jsonLabel !== null ? `Type: ${jsonLabel}.` : "Enter JSON."]
          .filter(Boolean)
          .join(" ")
      : param.doc;
  const hint = listHint ?? jsonHint ?? defaultHintFor(param);

  return (
    <Field
      label={humanize(param.name)}
      name={param.name}
      hint={hint ?? undefined}
      error={error}
      aside={param.required ? "Required" : undefined}
    >
      {control}
    </Field>
  );
}

function countValues(value: string): string {
  const lines = value.split("\n").filter((line) => line.trim().length > 0);
  return lines.length === 1 ? "1 value" : `${lines.length} values`;
}
