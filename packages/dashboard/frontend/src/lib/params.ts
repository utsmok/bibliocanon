/**
 * Pure helpers behind the explore run form: parameter input kinds, form
 * values to client args, URL state encode and decode, and the run request.
 * No React and no fetching, so everything here is unit-testable.
 */

import type { MethodSpec, ParamSpec, RunRequest } from "../api/types";
import { formatArgsSummary } from "./format";

/** The input control a parameter of one type renders as. */
export type InputKind =
  | "text"
  | "integer"
  | "number"
  | "boolean"
  | "enum"
  | "list"
  | "json"
  | "date";

/** Map a ParamType to the control kind the form renders. */
export function inputKindFor(param: ParamSpec): InputKind {
  switch (param.type) {
    case "string":
      return "text";
    case "integer":
      return "integer";
    case "number":
      return "number";
    case "boolean":
      return "boolean";
    case "enum":
      return "enum";
    case "string_list":
      return "list";
    case "json":
      return "json";
    case "date":
      return "date";
  }
}

/**
 * One raw form value per parameter, always a string so partial typing
 * survives. "" means unset: the arg is omitted and the client default
 * applies. Booleans use "" (unset), "true", or "false" because a checkbox
 * cannot show a placeholder.
 */
export type FormValues = Record<string, string>;

/** The placeholder text for an unset parameter, from its default. */
export function placeholderFor(param: ParamSpec): string | undefined {
  if (param.default === undefined || param.default === null || param.default === "") return undefined;
  if (param.type === "boolean") return undefined;
  if (param.type === "json") return JSON.stringify(param.default);
  if (param.type === "string_list") {
    return Array.isArray(param.default) ? param.default.join("\n") : String(param.default);
  }
  return String(param.default);
}

/** Hint under the control for a default the placeholder cannot carry. */
export function defaultHintFor(param: ParamSpec): string | null {
  if (param.type !== "boolean") return null;
  if (typeof param.default !== "boolean") return null;
  return `Default ${param.default ? "on" : "off"}`;
}

export type ParseResult = { ok: true; value: unknown } | { ok: false; error: string };

const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

/** Parse one raw form value into the client arg for that parameter. */
export function parseParamValue(param: ParamSpec, raw: string | undefined): ParseResult {
  const text = raw ?? "";
  if (text === "") {
    if (param.required) return { ok: false, error: "Required" };
    return { ok: true, value: undefined };
  }
  switch (param.type) {
    case "string":
    case "enum":
      return { ok: true, value: text };
    case "date":
      return DATE_PATTERN.test(text)
        ? { ok: true, value: text }
        : { ok: false, error: "Use the YYYY-MM-DD format" };
    case "integer":
      return /^-?\d+$/.test(text.trim())
        ? { ok: true, value: Number(text.trim()) }
        : { ok: false, error: "Enter a whole number" };
    case "number": {
      const value = Number(text.trim());
      return Number.isFinite(value)
        ? { ok: true, value }
        : { ok: false, error: "Enter a number" };
    }
    case "boolean":
      return text === "true" || text === "false"
        ? { ok: true, value: text === "true" }
        : { ok: false, error: "Required" };
    case "string_list": {
      const lines = text
        .split("\n")
        .map((line) => line.trim())
        .filter((line) => line.length > 0);
      if (lines.length > 0) return { ok: true, value: lines };
      return param.required ? { ok: false, error: "Required" } : { ok: true, value: undefined };
    }
    case "json": {
      try {
        return { ok: true, value: JSON.parse(text) as unknown };
      } catch {
        return { ok: false, error: "Enter valid JSON" };
      }
    }
  }
}

/** Turn the form's raw values into client args, plus one error per bad field. */
export function argsFromFormValues(
  method: MethodSpec,
  values: FormValues,
): { args: Record<string, unknown>; errors: Record<string, string> } {
  const args: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const param of method.params) {
    const result = parseParamValue(param, values[param.name]);
    if (result.ok) {
      if (result.value !== undefined) args[param.name] = result.value;
    } else {
      errors[param.name] = result.error;
    }
  }
  return { args, errors };
}

/** Turn stored args back into raw form values; unknown params are dropped. */
export function formValuesFromArgs(method: MethodSpec, args: Record<string, unknown>): FormValues {
  const values: FormValues = {};
  for (const param of method.params) {
    const value = args[param.name];
    if (value === undefined || value === null) {
      values[param.name] = "";
      continue;
    }
    switch (param.type) {
      case "boolean":
        values[param.name] = value === true ? "true" : value === false ? "false" : "";
        break;
      case "string_list":
        values[param.name] = Array.isArray(value) ? value.map(String).join("\n") : String(value);
        break;
      case "json":
        values[param.name] = JSON.stringify(value, null, 2);
        break;
      default:
        values[param.name] = String(value);
    }
  }
  return values;
}

/** What the user selected, mirrored into the URL so runs are linkable. */
export interface Selection {
  client: string;
  /** null for a method on the client itself. */
  resource: string | null;
  method: string;
  args: Record<string, unknown>;
}

/** Read a selection from the URL; null when client or method is missing. */
export function decodeSelection(params: URLSearchParams): Selection | null {
  const client = params.get("client");
  const method = params.get("method");
  if (client === null || method === null || client === "" || method === "") return null;
  const resource = params.get("resource");
  let args: Record<string, unknown> = {};
  const rawArgs = params.get("args");
  if (rawArgs !== null) {
    try {
      const parsed = JSON.parse(rawArgs) as unknown;
      if (parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)) {
        args = parsed as Record<string, unknown>;
      }
    } catch {
      // Malformed args in a shared link: start from an empty form.
    }
  }
  return { client, resource: resource === null || resource === "" ? null : resource, method, args };
}

/** URL search entries for a selection; empty args and resources are omitted. */
export function selectionToParams(selection: Selection): [string, string][] {
  const entries: [string, string][] = [
    ["client", selection.client],
    ["method", selection.method],
  ];
  if (selection.resource !== null) entries.push(["resource", selection.resource]);
  if (Object.keys(selection.args).length > 0) {
    entries.push(["args", JSON.stringify(selection.args)]);
  }
  return entries;
}

/** The RunRequest the form submits for this selection and cache controls. */
export function runRequest(
  selection: Selection,
  cache: { refresh: boolean; maxAgeHours: number | null },
): RunRequest {
  return {
    client: selection.client,
    resource: selection.resource,
    method: selection.method,
    args: selection.args,
    refresh: cache.refresh,
    ...(cache.maxAgeHours === null ? {} : { max_age_hours: cache.maxAgeHours }),
  };
}

/** "works.get(W123)" for the provenance line and history entries. */
export function callSummary(resource: string | null, method: string, args: Record<string, unknown>): string {
  const owner = resource ?? "client";
  const summary = formatArgsSummary(args);
  return summary === "" ? `${owner}.${method}()` : `${owner}.${method}(${summary})`;
}
