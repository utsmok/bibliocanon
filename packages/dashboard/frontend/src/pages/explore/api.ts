/** Explore-specific API calls that the shared hooks do not cover yet. */

import { api, post } from "../../api/client";
import type { ItemsPage, RunRequest, RunResult } from "../../api/types";

/** One node of a pydantic JSON schema, as GET /api/schema/{model} returns it. */
export interface SchemaNode {
  type?: string;
  format?: string;
  description?: string;
  title?: string;
  items?: SchemaNode;
  $ref?: string;
  anyOf?: SchemaNode[];
}

/** Loose shape of a model schema; properties may be absent. */
export interface ModelSchema {
  title?: string;
  description?: string;
  properties?: Record<string, SchemaNode>;
  required?: string[];
}

/** Run one client call. */
export function runCall(request: RunRequest): Promise<RunResult> {
  return post<RunResult>("/api/runs", request);
}

/**
 * Query string of the run's URL, rebuilt from the request that was
 * submitted, so the link reflects the call even if the form moved on.
 */
export function queryFromRequest(request: RunRequest): string {
  const params = new URLSearchParams();
  params.set("client", request.client);
  if (request.resource !== null && request.resource !== undefined && request.resource !== "") {
    params.set("resource", request.resource);
  }
  params.set("method", request.method);
  if (Object.keys(request.args).length > 0) params.set("args", JSON.stringify(request.args));
  if (request.refresh) params.set("refresh", "1");
  if (request.max_age_hours !== null && request.max_age_hours !== undefined) {
    params.set("max_age", String(request.max_age_hours));
  }
  return params.toString();
}

/** One page of a run's items beyond the first 50. */
export function fetchItems(runId: number, offset: number): Promise<ItemsPage> {
  return api<ItemsPage>(`/api/runs/${runId}/items?offset=${offset}&limit=50`);
}

/** JSON schema of a result model, cached by react-query. */
export function fetchModelSchema(model: string): Promise<ModelSchema> {
  return api<ModelSchema>(`/api/schema/${model}`);
}

/**
 * Raw stored body of one HTTP exchange. The shared `api` wrapper always
 * parses JSON, so this reads the response as text directly.
 */
export async function fetchHttpBody(httpId: number): Promise<string> {
  const response = await fetch(`/api/http/${httpId}`);
  if (!response.ok) {
    throw new Error(`/api/http/${httpId} failed with status ${response.status}`);
  }
  return response.text();
}

/** Short type label for a raw json_schema object of a json parameter. */
export function jsonSchemaLabel(
  schema: Record<string, unknown> | null | undefined,
): string | null {
  if (schema === null || schema === undefined) return null;
  const type = typeof schema.type === "string" ? schema.type : null;
  if (type === "array" && typeof schema.items === "object" && schema.items !== null) {
    const itemType = (schema.items as Record<string, unknown>).type;
    return `array of ${typeof itemType === "string" ? itemType : "value"}`;
  }
  return type;
}

/** Short type label for a schema node: "string", "string | null", "Work". */
export function schemaTypeLabel(node: SchemaNode | undefined): string {
  if (node === undefined) return "unknown";
  if (node.$ref !== undefined) {
    const name = node.$ref.split("/").at(-1) ?? node.$ref;
    return name.replace(/([a-z0-9])([A-Z])/g, "$1 $2");
  }
  if (node.anyOf !== undefined) {
    return node.anyOf.map(schemaTypeLabel).join(" | ");
  }
  const base = node.type === "array" ? `array of ${schemaTypeLabel(node.items)}` : (node.type ?? "unknown");
  return base;
}
