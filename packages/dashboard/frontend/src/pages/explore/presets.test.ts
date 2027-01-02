import { describe, expect, it } from "vitest";
import { PRESET_MODULES, presetsFor } from "./presets";
import type { ClientSpec } from "../../api/types";
import type { CatalogExample } from "./presets";

function makeClient(module: string, examples: ClientSpec["examples"] = []): ClientSpec {
  return {
    module,
    title: module,
    client_class: "Client",
    doc: null,
    docs_url: "https://example.com",
    settings: [],
    resources: [],
    client_methods: [],
    examples,
  };
}

describe("PRESET_MODULES", () => {
  it("gives each mapped client one example, runnable or selecting the client only", () => {
    for (const module of PRESET_MODULES) {
      const presets = presetsFor(makeClient(module));
      expect(presets, module).toHaveLength(1);
      const preset = presets[0]!;
      expect(preset.label, module).not.toBe("");
      // Only these clients have no runnable method; every other preset must run.
      expect(preset.method === null, module).toBe(["jct", "opencitations", "rxiv"].includes(module));
      if (preset.method === null) {
        expect(preset.resource, module).toBeNull();
        expect(preset.args, module).toEqual({});
      } else {
        expect(preset.method, module).not.toBe("");
      }
    }
  });
});

describe("presetsFor", () => {
  it("returns an empty list for a client neither side covers", () => {
    expect(presetsFor(makeClient("somebrandnewclient"))).toEqual([]);
  });

  it("falls back to the local map for a client without catalog examples", () => {
    const [preset] = presetsFor(makeClient("openalex"));
    expect(preset).toMatchObject({ resource: "works", method: "get" });
    expect(preset!.args.id).toBeDefined();
  });

  it("prefers the catalog's curated examples", () => {
    const examples: CatalogExample[] = [
      { label: "Cited works", resource: "works", method: "get", args: { id: "W1" } },
    ];
    const presets = presetsFor(makeClient("openalex", examples));
    expect(presets).toEqual([{ label: "Cited works", resource: "works", method: "get", args: { id: "W1" } }]);
  });
});
