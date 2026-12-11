/**
 * One-click example calls per client. The backend catalog may carry curated
 * examples per client (`ClientSpec.examples`); those win. This map covers
 * every client that ships without one, so the form never starts blank.
 */

import type { ClientSpec } from "../../api/types";

export interface ClientPreset {
  /** Button text. */
  label: string;
  /** Resource name, dotted for nested namespaces; null for client methods. */
  resource: string | null;
  /** Method name; null when the client exposes no runnable method. */
  method: string | null;
  args: Record<string, unknown>;
}

/** One curated example from the catalog, as `RunExample` spells it. */
export interface CatalogExample {
  label: string;
  doc?: string | null;
  resource: string | null;
  method: string;
  args: Record<string, unknown>;
}

const PRESETS: Record<string, ClientPreset> = {
  arxiv: { label: "Example", resource: "query", method: "get", args: { id: "1706.03762" } },
  base: { label: "Example", resource: "documents", method: "search", args: { query: "open peer review" } },
  clinicaltrials: { label: "Example", resource: "studies", method: "get", args: { id: "NCT00841061" } },
  core: { label: "Example", resource: "works", method: "get", args: { id: "8848131" } },
  crossref: { label: "Example", resource: "works", method: "get", args: { id: "10.1038/nature12373" } },
  datacite: { label: "Example", resource: "dois", method: "get", args: { id: "10.5438/0012" } },
  dataverse: { label: "Example", resource: "search", method: "search", args: { query: "climate" } },
  dblp: { label: "Example", resource: "publications", method: "search", args: { query: "vector database" } },
  doaj: { label: "Example", resource: "journals", method: "get", args: { id: "1932-6203" } },
  doi: { label: "Example", resource: null, method: "agency", args: { doi: "10.1038/nature12373" } },
  dryad: { label: "Example", resource: "datasets", method: "get", args: { id: "10.5061/dryad.7rh4625" } },
  europepmc: { label: "Example", resource: "articles", method: "get", args: { id: "MED:23903748" } },
  figshare: { label: "Example", resource: "articles", method: "search", args: { query: "open data" } },
  gleif: { label: "Example", resource: "lei_records", method: "get", args: { id: "529900IYQRX2JSSIZA36" } },
  hal: { label: "Example", resource: "documents", method: "get", args: { id: "hal-03923934" } },
  hkdir: { label: "Example", resource: "publishers", method: "get", args: { id: "478900" } },
  identifiersdotorg: { label: "Example", resource: "namespaces", method: "get", args: { id: "PMC" } },
  inspirehep: { label: "Example", resource: "literature", method: "get", args: { id: "451647" } },
  issn: { label: "Example", resource: "records", method: "get", args: { id: "0028-0836" } },
  // These three expose no runnable methods yet; selecting the client is all
  // the preset can do.
  jct: { label: "Example", resource: null, method: null, args: {} },
  jufo: { label: "Example", resource: "channels", method: "get", args: { id: "64592" } },
  lobidgnd: { label: "Example", resource: "authorities", method: "get", args: { id: "118540238" } },
  mesh: { label: "Example", resource: "lookup", method: "descriptors", args: { label: "crispr", match: "contains" } },
  mirabel: { label: "Example", resource: "titres", method: "get", args: { id: "1169-1018" } },
  nasads: { label: "Example", resource: "records", method: "get", args: { id: "2018Sci...359.1453C" } },
  nihreporter: { label: "Example", resource: "projects", method: "search", args: { query: "brain" } },
  nsfawards: { label: "Example", resource: "awards", method: "get", args: { id: "1052893" } },
  openaire: { label: "Example", resource: "research_products", method: "get", args: { id: "10.1038/nature12373" } },
  openalex: { label: "Example", resource: "works", method: "get", args: { id: "W2741809807" } },
  opencitations: { label: "Example", resource: null, method: null, args: {} },
  openlibrary: { label: "Example", resource: "works", method: "get", args: { id: "OL45804W" } },
  openpolicyfinder: { label: "Example", resource: "funders", method: "get", args: { id: "1097-0142" } },
  orcid: { label: "Example", resource: "records", method: "get", args: { id: "0000-0002-1694-233X" } },
  osfpreprints: { label: "Example", resource: "preprints", method: "get", args: { id: "muryv_v2" } },
  pubmed: { label: "Example", resource: "ids", method: "search", args: { query: "crispr" } },
  raid: { label: "Example", resource: "raids", method: "get", args: { id: "10.26259/488751" } },
  re3data: { label: "Example", resource: "repositories", method: "search", args: { query: "genomics" } },
  ror: { label: "Example", resource: "organizations", method: "get", args: { id: "006hf6230" } },
  rxiv: { label: "Example", resource: null, method: null, args: {} },
  semanticscholar: { label: "Example", resource: "papers", method: "get", args: { id: "1741101" } },
  signposting: {
    label: "Example",
    resource: null,
    method: "resolve",
    args: { url: "https://www.nature.com/articles/nature12373" },
  },
  softwareheritage: {
    label: "Example",
    resource: "origins",
    method: "get",
    args: { id: "https://github.com/python/cpython" },
  },
  ukrigtr: { label: "Example", resource: "projects", method: "get", args: { id: "EP/V000225/1" } },
  viaf: { label: "Example", resource: "clusters", method: "get", args: { id: "102333412" } },
  wikidata: { label: "Example", resource: "entities", method: "get", args: { id: "Q42" } },
  zenodo: { label: "Example", resource: "records", method: "get", args: { id: "10.5281/zenodo.24378467" } },
};

/**
 * Example calls for one client: the catalog's curated examples when it has
 * any, otherwise this map's entry. A client without either (no runnable
 * methods) gets an empty list.
 */
export function presetsFor(client: ClientSpec): ClientPreset[] {
  const curated = catalogExamples(client);
  if (curated.length > 0) {
    return curated.map((example) => ({
      label: example.label,
      resource: example.resource,
      method: example.method,
      args: example.args,
    }));
  }
  const local = PRESETS[client.module];
  return local === undefined ? [] : [local];
}

/** The catalog's examples for one client, read defensively across schemas. */
export function catalogExamples(client: ClientSpec): CatalogExample[] {
  if (!("examples" in client)) return [];
  const examples: unknown = client.examples;
  if (!Array.isArray(examples)) return [];
  return examples.filter(isCatalogExample);
}

function isCatalogExample(value: unknown): value is CatalogExample {
  if (value === null || typeof value !== "object") return false;
  const example = value as Record<string, unknown>;
  return (
    typeof example.label === "string" &&
    example.label !== "" &&
    typeof example.method === "string" &&
    example.method !== "" &&
    (example.resource === null || typeof example.resource === "string") &&
    example.args !== null &&
    typeof example.args === "object" &&
    !Array.isArray(example.args)
  );
}

/** Modules the fallback map must cover; every other client needs a catalog example. */
export const PRESET_MODULES = Object.keys(PRESETS).sort();
