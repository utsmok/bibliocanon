/**
 * Source codes and hues from DESIGN.md. Hues color only the source chip's
 * swatch and the Sources matrix header underline; never anything else.
 */

export interface SourceInfo {
  /** Source name as the canon API spells it. */
  name: string;
  /** Two-letter display code. */
  code: string;
  /** Hue for the chip swatch and matrix underline. */
  hue: string;
  /** Human display name. */
  title: string;
}

const KNOWN: Record<string, { code: string; hue: string; title: string }> = {
  openalex: { code: "OX", hue: "#c2410c", title: "OpenAlex" },
  crossref: { code: "CR", hue: "#2563eb", title: "Crossref" },
  datacite: { code: "DC", hue: "#0f766e", title: "DataCite" },
  openaire: { code: "AI", hue: "#7c3aed", title: "OpenAIRE" },
  europepmc: { code: "EP", hue: "#be123c", title: "Europe PMC" },
  opencitations: { code: "OC", hue: "#4d7c0f", title: "OpenCitations" },
  orcid: { code: "OR", hue: "#65a30d", title: "ORCID" },
  ror: { code: "RR", hue: "#0e7490", title: "ROR" },
  wikidata: { code: "WD", hue: "#9d174d", title: "Wikidata" },
  issn: { code: "IS", hue: "#1d4ed8", title: "ISSN Portal" },
  doaj: { code: "DJ", hue: "#b45309", title: "DOAJ" },
  crossref_funder: { code: "CF", hue: "#1e40af", title: "Crossref Funder" },
  nihreporter: { code: "NI", hue: "#334155", title: "NIH RePORTER" },
  nsfawards: { code: "NS", hue: "#0369a1", title: "NSF Awards" },
  ukrigtr: { code: "UK", hue: "#6d28d9", title: "UKRI Gateway" },
  arxiv: { code: "AX", hue: "#b91c1c", title: "arXiv" },
  raid: { code: "RA", hue: "#047857", title: "RAiD" },
  oai: { code: "RP", hue: "#57534e", title: "OAI repository" },
};

/** Info for one source; unknown sources take their first two letters and slate. */
export function sourceInfo(name: string): SourceInfo {
  const known = KNOWN[name];
  if (known) return { name, ...known };
  return {
    name,
    code: name.slice(0, 2).toUpperCase(),
    hue: "var(--slate-text)",
    title: name,
  };
}
