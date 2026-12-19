import { describe, expect, it } from "vitest";
import type { MethodSpec, ParamSpec } from "../api/types";
import {
  argsFromFormValues,
  callSummary,
  decodeSelection,
  defaultHintFor,
  formValuesFromArgs,
  inputKindFor,
  parseParamValue,
  placeholderFor,
  runRequest,
  selectionToParams,
} from "./params";

function param(overrides: Partial<ParamSpec> & { name: string }): ParamSpec {
  return { type: "string", required: false, choices: [], ...overrides };
}

const method: MethodSpec = {
  name: "get",
  doc: null,
  shape: "one",
  cacheable_per_entity: true,
  params: [
    param({ name: "id", required: true }),
    param({ name: "select", type: "string_list" }),
    param({ name: "per_page", type: "integer", default: 25 }),
    param({ name: "from", type: "date" }),
    param({ name: "sort", type: "enum", choices: ["score", "label"] }),
    param({ name: "filter", type: "json" }),
    param({ name: "brief", type: "boolean" }),
    param({ name: "min_cited_by", type: "number" }),
  ],
};

describe("inputKindFor", () => {
  it("maps every ParamType to its control kind", () => {
    expect(inputKindFor(param({ name: "a", type: "string" }))).toBe("text");
    expect(inputKindFor(param({ name: "a", type: "integer" }))).toBe("integer");
    expect(inputKindFor(param({ name: "a", type: "number" }))).toBe("number");
    expect(inputKindFor(param({ name: "a", type: "boolean" }))).toBe("boolean");
    expect(inputKindFor(param({ name: "a", type: "enum" }))).toBe("enum");
    expect(inputKindFor(param({ name: "a", type: "string_list" }))).toBe("list");
    expect(inputKindFor(param({ name: "a", type: "json" }))).toBe("json");
    expect(inputKindFor(param({ name: "a", type: "date" }))).toBe("date");
  });
});

describe("parseParamValue", () => {
  it("treats empty as omitted, unless the param is required", () => {
    expect(parseParamValue(param({ name: "x" }), "")).toEqual({ ok: true, value: undefined });
    expect(parseParamValue(param({ name: "x" }), undefined)).toEqual({ ok: true, value: undefined });
    expect(parseParamValue(param({ name: "x", required: true }), "")).toEqual({
      ok: false,
      error: "Required",
    });
  });

  it("accepts whole integers only", () => {
    expect(parseParamValue(param({ name: "n", type: "integer" }), "42")).toEqual({ ok: true, value: 42 });
    expect(parseParamValue(param({ name: "n", type: "integer" }), " -3 ")).toEqual({ ok: true, value: -3 });
    expect(parseParamValue(param({ name: "n", type: "integer" }), "3.5")).toEqual({
      ok: false,
      error: "Enter a whole number",
    });
    expect(parseParamValue(param({ name: "n", type: "integer" }), "abc")).toEqual({
      ok: false,
      error: "Enter a whole number",
    });
  });

  it("accepts finite numbers only", () => {
    expect(parseParamValue(param({ name: "n", type: "number" }), "1.5")).toEqual({ ok: true, value: 1.5 });
    expect(parseParamValue(param({ name: "n", type: "number" }), "oops")).toEqual({
      ok: false,
      error: "Enter a number",
    });
  });

  it("checks the date format", () => {
    expect(parseParamValue(param({ name: "d", type: "date" }), "2021-05-01")).toEqual({
      ok: true,
      value: "2021-05-01",
    });
    expect(parseParamValue(param({ name: "d", type: "date" }), "May 2021")).toEqual({
      ok: false,
      error: "Use the YYYY-MM-DD format",
    });
  });

  it("splits a list one entry per non-empty line", () => {
    expect(parseParamValue(param({ name: "l", type: "string_list" }), "a\n b \n\nc\n")).toEqual({
      ok: true,
      value: ["a", "b", "c"],
    });
    expect(parseParamValue(param({ name: "l", type: "string_list" }), "  \n ")).toEqual({
      ok: true,
      value: undefined,
    });
    expect(parseParamValue(param({ name: "l", type: "string_list", required: true }), "  \n ")).toEqual({
      ok: false,
      error: "Required",
    });
  });

  it("parses JSON and reports invalid input", () => {
    expect(parseParamValue(param({ name: "j", type: "json" }), '{"x": 1}')).toEqual({
      ok: true,
      value: { x: 1 },
    });
    expect(parseParamValue(param({ name: "j", type: "json" }), "[1, 2]")).toEqual({
      ok: true,
      value: [1, 2],
    });
    expect(parseParamValue(param({ name: "j", type: "json" }), "{x: 1}")).toEqual({
      ok: false,
      error: "Enter valid JSON",
    });
  });

  it("maps boolean strings to real booleans", () => {
    expect(parseParamValue(param({ name: "b", type: "boolean" }), "true")).toEqual({ ok: true, value: true });
    expect(parseParamValue(param({ name: "b", type: "boolean" }), "false")).toEqual({ ok: true, value: false });
    expect(parseParamValue(param({ name: "b", type: "boolean" }), "maybe")).toEqual({
      ok: false,
      error: "Required",
    });
  });
});

describe("argsFromFormValues", () => {
  it("collects valid values and drops unset ones", () => {
    const result = argsFromFormValues(method, {
      id: "W2741809807",
      per_page: "25",
      select: "doi\n title",
      from: "",
      brief: "true",
    });
    expect(result.args).toEqual({
      id: "W2741809807",
      per_page: 25,
      select: ["doi", "title"],
      brief: true,
    });
    expect(result.errors).toEqual({});
  });

  it("reports one error per invalid field and skips those args", () => {
    const result = argsFromFormValues(method, {
      id: "",
      per_page: "x",
      filter: "{oops}",
    });
    expect(result.args).toEqual({});
    expect(result.errors).toEqual({
      id: "Required",
      per_page: "Enter a whole number",
      filter: "Enter valid JSON",
    });
  });
});

describe("formValuesFromArgs", () => {
  it("roundtrips args through form values", () => {
    const args = {
      id: "W2741809807",
      per_page: 25,
      select: ["doi", "title"],
      from: "2020-01-01",
      sort: "score",
      filter: { open_access: true },
      brief: true,
      min_cited_by: 2.5,
    };
    const values = formValuesFromArgs(method, args);
    expect(values).toEqual({
      id: "W2741809807",
      per_page: "25",
      select: "doi\ntitle",
      from: "2020-01-01",
      sort: "score",
      filter: '{\n  "open_access": true\n}',
      brief: "true",
      min_cited_by: "2.5",
    });
    const back = argsFromFormValues(method, values);
    expect(back.errors).toEqual({});
    expect(back.args).toEqual(args);
  });

  it("leaves unset params empty and drops unknown keys", () => {
    expect(formValuesFromArgs(method, { unrelated: 1, per_page: 10 })).toEqual({
      ...formValuesFromArgs(method, {}),
      per_page: "10",
    });
    expect(formValuesFromArgs(method, {})).toEqual({
      id: "",
      select: "",
      per_page: "",
      from: "",
      sort: "",
      filter: "",
      brief: "",
      min_cited_by: "",
    });
  });

  it("reads a false boolean as an explicit off value", () => {
    expect(formValuesFromArgs(method, { brief: false }).brief).toBe("false");
  });
});

describe("selection URL state", () => {
  const selection = {
    client: "openalex",
    resource: "works",
    method: "get",
    args: { id: "W2741809807", select: ["doi"] },
  };

  it("roundtrips through URLSearchParams", () => {
    const params = new URLSearchParams(selectionToParams(selection));
    expect(decodeSelection(params)).toEqual(selection);
  });

  it("omits empty args and null resources", () => {
    const params = new URLSearchParams(selectionToParams({ ...selection, resource: null, args: {} }));
    expect(params.get("resource")).toBeNull();
    expect(params.get("args")).toBeNull();
    expect(decodeSelection(params)).toEqual({ ...selection, resource: null, args: {} });
  });

  it("returns null without client or method", () => {
    expect(decodeSelection(new URLSearchParams("client=openalex"))).toBeNull();
    expect(decodeSelection(new URLSearchParams("method=get"))).toBeNull();
  });

  it("survives malformed args JSON", () => {
    const params = new URLSearchParams({ client: "openalex", method: "get", args: "{not json" });
    expect(decodeSelection(params)).toEqual({ client: "openalex", resource: null, method: "get", args: {} });
  });

  it("rejects non-object args such as arrays", () => {
    const params = new URLSearchParams({ client: "c", method: "m", args: "[1,2]" });
    expect(decodeSelection(params)?.args).toEqual({});
  });
});

describe("runRequest", () => {
  it("passes the cache controls through", () => {
    const selection = { client: "openalex", resource: "works", method: "get", args: { id: "W1" } };
    expect(runRequest(selection, { refresh: false, maxAgeHours: null })).toEqual({
      client: "openalex",
      resource: "works",
      method: "get",
      args: { id: "W1" },
      refresh: false,
    });
    expect(runRequest(selection, { refresh: true, maxAgeHours: 24 }).max_age_hours).toBe(24);
  });
});

describe("callSummary", () => {
  it("formats resource methods, client methods, and empty args", () => {
    expect(callSummary("works", "get", { id: "W1" })).toBe("works.get(id = W1)");
    expect(callSummary(null, "autocomplete", { q: "robots" })).toBe("client.autocomplete(q = robots)");
    expect(callSummary("works", "count", {})).toBe("works.count()");
  });
});

describe("placeholders and hints", () => {
  it("shows defaults as placeholder text", () => {
    expect(placeholderFor(param({ name: "n", type: "integer", default: 25 }))).toBe("25");
    expect(placeholderFor(param({ name: "l", type: "string_list", default: ["a", "b"] }))).toBe("a\nb");
    expect(placeholderFor(param({ name: "j", type: "json", default: { x: 1 } }))).toBe('{"x":1}');
    expect(placeholderFor(param({ name: "x" }))).toBeUndefined();
    expect(placeholderFor(param({ name: "b", type: "boolean", default: true }))).toBeUndefined();
  });

  it("gives booleans a default hint instead", () => {
    expect(defaultHintFor(param({ name: "b", type: "boolean", default: true }))).toBe("Default on");
    expect(defaultHintFor(param({ name: "b", type: "boolean", default: false }))).toBe("Default off");
    expect(defaultHintFor(param({ name: "b", type: "boolean" }))).toBeNull();
    expect(defaultHintFor(param({ name: "x", default: 3 }))).toBeNull();
  });
});
