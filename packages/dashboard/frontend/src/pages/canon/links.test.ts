import { describe, expect, it } from "vitest";
import {
  externalUrl,
  formatAmount,
  parseCanonicalId,
  resolveKindFor,
  safeHttpUrl,
  yearRange,
} from "./links";

describe("parseCanonicalId", () => {
  it("splits a urn into scheme and value", () => {
    expect(parseCanonicalId("urn:biblio:work:doi:10.1234/abc")).toEqual({
      scheme: "doi",
      value: "10.1234/abc",
    });
  });

  it("keeps colons inside the value", () => {
    expect(parseCanonicalId("urn:biblio:work:url:https://example.org/a:b")).toEqual({
      scheme: "url",
      value: "https://example.org/a:b",
    });
    expect(parseCanonicalId("urn:biblio:project:award:EC/101057699")).toEqual({
      scheme: "award",
      value: "EC/101057699",
    });
  });

  it("parses a bare scheme:value id", () => {
    expect(parseCanonicalId("orcid:0000-0002-1825-0097")).toEqual({
      scheme: "orcid",
      value: "0000-0002-1825-0097",
    });
  });

  it("returns null without a value or scheme", () => {
    expect(parseCanonicalId("urn:biblio:work:doi")).toBeNull();
    expect(parseCanonicalId("nodscheme")).toBeNull();
  });
});

describe("safeHttpUrl", () => {
  it("accepts http and https", () => {
    expect(safeHttpUrl("https://doi.org/10.1/x")).toBe("https://doi.org/10.1/x");
    expect(safeHttpUrl("http://example.org")).toBe("http://example.org");
  });

  it("rejects other protocols and garbage", () => {
    expect(safeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(safeHttpUrl("JAVASCRIPT:alert(1)")).toBeNull();
    expect(safeHttpUrl("data:text/html,hi")).toBeNull();
    expect(safeHttpUrl("not a url")).toBeNull();
  });
});

describe("resolveKindFor", () => {
  it("maps schemes to entity kinds", () => {
    expect(resolveKindFor("doi", "10.1234/x")).toBe("work");
    expect(resolveKindFor("pmid", "123")).toBe("work");
    expect(resolveKindFor("orcid", "0000-0002-1825-0097")).toBe("person");
    expect(resolveKindFor("ror", "006hf6230")).toBe("organization");
    expect(resolveKindFor("issn", "0028-0836")).toBe("venue");
    expect(resolveKindFor("award", "EC/101057699")).toBe("project");
    expect(resolveKindFor("openaire", "12345")).toBe("project");
  });

  it("treats a Crossref funder DOI as an organization", () => {
    expect(resolveKindFor("doi", "10.13039/501100003246")).toBe("organization");
  });

  it("decides OpenAlex kinds by the id's first letter", () => {
    expect(resolveKindFor("openalex", "W123")).toBe("work");
    expect(resolveKindFor("openalex", "a456")).toBe("person");
    expect(resolveKindFor("openalex", "I789")).toBe("organization");
    expect(resolveKindFor("openalex", "S012")).toBe("venue");
    expect(resolveKindFor("openalex", "3309")).toBeNull();
  });

  it("returns null for ambiguous or unknown schemes", () => {
    expect(resolveKindFor("wikidata", "Q42")).toBeNull();
    expect(resolveKindFor("url", "https://example.org")).toBeNull();
  });
});

describe("yearRange", () => {
  it("formats both ends, an open end, and a lone end year", () => {
    expect(yearRange(1999, 2009)).toBe("1999 to 2009");
    expect(yearRange(1869, null)).toBe("1869 to present");
    expect(yearRange(null, 2024)).toBe("until 2024");
    expect(yearRange(null, null)).toBeNull();
  });
});

describe("formatAmount", () => {
  it("formats the value with grouping and the currency", () => {
    expect(formatAmount({ value: 799446, currency: "EUR" })).toBe("799,446 EUR");
    expect(formatAmount({ value: 12850, currency: "USD" })).toBe("12,850 USD");
  });

  it("returns null when the amount or currency is missing", () => {
    expect(formatAmount({ value: 799446 })).toBeNull();
    expect(formatAmount(null)).toBeNull();
    expect(formatAmount("950 EUR")).toBeNull();
  });
});

describe("externalUrl", () => {
  it("builds authority pages for known schemes", () => {
    expect(externalUrl("doi", "10.1234/x")).toBe("https://doi.org/10.1234/x");
    expect(externalUrl("openalex", "W123")).toBe("https://openalex.org/W123");
  });

  it("returns null when no authority page exists", () => {
    expect(externalUrl("award", "EC/1")).toBeNull();
    expect(externalUrl("wikidata", "Q42")).toBeNull();
  });
});
