import { describe, expect, it } from "vitest";
import { catalogExamples, PRESET_MODULES, presetsFor } from "./presets";
import type { ClientSpec } from "../../api/types";
import type { CatalogExample } from "./presets";

/** The modules GET /api/catalog returns; a new client must join the map. */
const CATALOG_MODULES = [
  "arxiv", "base", "clinicaltrials", "core", "crossref", "datacite", "dataverse",
  "dblp", "doaj", "doi", "dryad", "europepmc", "figshare", "gleif", "hal",
  "hkdir", "identifiersdotorg", "inspirehep", "issn", "jct", "jufo", "lobidgnd",
  "mesh", "mirabel", "nasads", "nihreporter", "nsfawards", "openaire", "openalex",
  "opencitations", "openlibrary", "openpolicyfinder", "orcid", "osfpreprints",
  "pubmed", "raid", "re3data", "ror", "rxiv", "semanticscholar", "signposting",
  "softwareheritage", "ukrigtr", "viaf", "wikidata", "zenodo",
].sort();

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
  it("covers every client in the catalog", () => {
    expect([...PRESET_MODULES].sort()).toEqual(CATALOG_MODULES);
  });

  it("maps a runnable example for every client that has methods", () => {
    const withoutMethods = ["jct", "opencitations", "rxiv"];
    for (const module of PRESET_MODULES) {
      const presets = presetsFor(makeClient(module));
      if (withoutMethods.includes(module)) {
        // The map covers them, but the preset names no runnable method.
        expect(presets[0]?.method, module).toBeNull();
      } else {
        expect(presets, module).toHaveLength(1);
        expect(presets[0]!.method, module).not.toBeNull();
        expect(presets[0]!.label, module).not.toBe("");
      }
    }
  });
});

describe("presetsFor", () => {
  it("falls back to the local map for a client without catalog examples", () => {
    const presets = presetsFor(makeClient("openalex"));
    expect(presets).toHaveLength(1);
    expect(presets[0]).toMatchObject({ resource: "works", method: "get", args: { id: "W2741809807" } });
  });

  it("returns an empty list for a client neither side covers", () => {
    expect(presetsFor(makeClient("somebrandnewclient"))).toEqual([]);
  });

  it("prefers the catalog's curated examples", () => {
    const examples: CatalogExample[] = [
      { label: "Cited works", resource: "works", method: "get", args: { id: "W1" } },
    ];
    const presets = presetsFor(makeClient("openalex", examples));
    expect(presets).toEqual([{ label: "Cited works", resource: "works", method: "get", args: { id: "W1" } }]);
  });
});

describe("catalogExamples", () => {
  it("ignores clients without the examples field", () => {
    expect(catalogExamples(makeClient("openalex"))).toEqual([]);
  });
});
