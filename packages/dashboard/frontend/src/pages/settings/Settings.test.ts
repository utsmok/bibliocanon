import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SettingInput, fieldChoices } from "./Settings";
import { paramHint } from "../explore/components/ParamField";
import { defaultHintFor } from "../../lib/params";
import type { SettingField } from "../../api/types";
import type { ParamSpec } from "../../api/types";

function field(overrides: Partial<SettingField> = {}): SettingField {
  return { name: "mode", env: "EXAMPLE_MODE", type: "enum", secret: false, doc: null, default: null, ...overrides };
}

describe("fieldChoices", () => {
  it("reads the choices contract", () => {
    expect(fieldChoices(field({ choices: ["core", "lite"] }))).toEqual(["core", "lite"]);
  });

  it("treats null and missing choices as no options", () => {
    expect(fieldChoices(field({ choices: null }))).toEqual([]);
    expect(fieldChoices(field())).toEqual([]);
  });
});

function param(overrides: Partial<ParamSpec>): ParamSpec {
  return { name: "q", type: "string", required: false, choices: [], ...overrides };
}

describe("paramHint", () => {
  it("always tells list parameters the one-per-line format", () => {
    expect(paramHint(param({ type: "string_list", doc: "The ids to fetch." }), "3 values")).toMatch(
      /^The ids to fetch\..*per line.*3 values$/,
    );
    const bare = paramHint(param({ type: "string_list", doc: null }), "");
    expect(bare).toMatch(/per line/);
    expect(bare).not.toContain("·");
    expect(paramHint(param({ type: "string_list", doc: null }), "1 value")).toMatch(/per line.*1 value$/);
  });

  it("describes a json parameter's type, even with a doc", () => {
    expect(paramHint(param({ type: "json", doc: "Extra filters." }), "")).toMatch(/^Extra filters\..*JSON/);
    expect(
      paramHint(param({ type: "json", json_schema: { type: "array", items: { type: "string" } } }), ""),
    ).toContain("array of string");
  });

  it("falls back to the boolean default hint", () => {
    const spec = param({ type: "boolean", default: true });
    expect(paramHint(spec, "")).toBe(defaultHintFor(spec));
  });
});

describe("SettingInput", () => {
  it("forwards id and aria-describedby to every control branch", () => {
    const cases: SettingField[] = [
      field({ name: "token", type: "string", secret: true }),
      field({ name: "flag", type: "boolean" }),
      field({ name: "limit", type: "integer" }),
      field({ name: "ratio", type: "number" }),
      field({ name: "mode", type: "enum", choices: ["a", "b"] }),
      field({ name: "tags", type: "string_list" }),
      field({ name: "extra", type: "json" }),
      field({ name: "since", type: "date" }),
      field({ name: "label", type: "string" }),
    ];

    for (const spec of cases) {
      const html = renderToStaticMarkup(
        createElement(SettingInput, {
          field: spec,
          value: null,
          isSet: false,
          onChange: () => {},
          id: `field-${spec.name}`,
          "aria-describedby": `hint-${spec.name}`,
        }),
      );
      expect(html).toContain(`id="field-${spec.name}"`);
      expect(html).toContain(`aria-describedby="hint-${spec.name}"`);
    }
  });
});
