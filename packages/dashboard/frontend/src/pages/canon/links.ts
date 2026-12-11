/**
 * Pure helpers shared by the canon pages: canonical id parsing, safe
 * external URLs, the entity kind an identifier resolves to, venue year
 * ranges, and formatted amounts. Everything here is deterministic and
 * unit-tested in links.test.ts.
 */

import { asNumber, asRecord, asString } from "../../lib/canonview";
import { formatNumber } from "../../lib/format";

export type ResolveKind = "work" | "person" | "organization" | "venue" | "project";

/**
 * Split a `urn:biblio:<kind>:<scheme>:<value>` canonical id into scheme and
 * value. The value may itself contain colons (a URL, an `award:` id), so the
 * split takes the first colon after the fixed prefix, not the last overall.
 * Bare `scheme:value` strings parse the same way.
 */
export function parseCanonicalId(id: string): { scheme: string; value: string } | null {
  const rest = id.replace(/^urn:biblio:[^:]*:/, "");
  const colon = rest.indexOf(":");
  if (colon === -1) return null;
  const scheme = rest.slice(0, colon);
  const value = rest.slice(colon + 1);
  if (scheme === "" || value === "") return null;
  return { scheme, value };
}

/** The URL behind a resolvable identifier, or null when the scheme has no authority page. */
export function externalUrl(scheme: string, value: string): string | null {
  switch (scheme) {
    case "doi":
      return `https://doi.org/${value}`;
    case "orcid":
      return `https://orcid.org/${value}`;
    case "ror":
      return `https://ror.org/${value}`;
    case "issn":
    case "issnl":
      return `https://portal.issn.org/resource/ISSN/${value}`;
    case "openalex":
      return `https://openalex.org/${value}`;
    case "pmid":
      return `https://pubmed.ncbi.nlm.nih.gov/${value}`;
    case "pmcid":
      return `https://www.ncbi.nlm.nih.gov/pmc/articles/${value}`;
    case "arxiv":
      return `https://arxiv.org/abs/${value}`;
    default:
      return null;
  }
}

/** Only http(s) URLs may become links; anything else returns null. */
export function safeHttpUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") return url;
    return null;
  } catch {
    return null;
  }
}

/**
 * The canon entity kind an identifier of this scheme resolves to, or null
 * when the scheme is ambiguous or unresolvable in Canon. A Crossref funder
 * DOI (`10.13039/...`) is an organization, not a work. OpenAlex ids decide
 * by their first letter (W, A, I, S).
 */
export function resolveKindFor(scheme: string, value: string): ResolveKind | null {
  switch (scheme) {
    case "doi":
      return value.startsWith("10.13039/") ? "organization" : "work";
    case "pmid":
    case "pmcid":
    case "arxiv":
      return "work";
    case "orcid":
      return "person";
    case "ror":
      return "organization";
    case "issn":
    case "issnl":
      return "venue";
    case "openalex": {
      const letter = value.charAt(0).toUpperCase();
      if (letter === "W") return "work";
      if (letter === "A") return "person";
      if (letter === "I") return "organization";
      if (letter === "S") return "venue";
      return null;
    }
    case "award":
    case "openaire":
      return "project";
    default:
      return null;
  }
}

/**
 * A venue's year range in words: "1869 to present" when the end is open,
 * "until 2024" when only the end year is known, or null for no years.
 */
export function yearRange(start: number | null, end: number | null): string | null {
  if (start !== null && end !== null) return `${start} to ${end}`;
  if (start !== null) return `${start} to present`;
  if (end !== null) return `until ${end}`;
  return null;
}

/** An `{value, currency}` amount as "799,446 EUR"; null when incomplete. */
export function formatAmount(value: unknown): string | null {
  const record = asRecord(value);
  const amount = record === null ? null : asNumber(record.value);
  const currency = record === null ? null : asString(record.currency);
  if (amount === null || currency === null) return null;
  return `${formatNumber(amount)} ${currency}`;
}
