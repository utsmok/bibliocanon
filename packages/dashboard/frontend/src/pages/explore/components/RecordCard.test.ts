import { describe, expect, it } from "vitest";
import { extractIdentifiers, resolveTarget } from "./RecordCard";
import type { Identifier } from "./RecordCard";

function ids(...pairs: [string, string][]): Identifier[] {
  return pairs.map(([scheme, value]) => ({ scheme, value }));
}

describe("resolveTarget", () => {
  it("keeps an ISSN out of a work request", () => {
    const target = resolveTarget(ids(["doi", "10.1038/nature12373"], ["issn", "0028-0836"]));
    expect(target).toEqual({ kind: "work", ids: ["10.1038/nature12373"] });
  });

  it("resolves a venue-only record as a venue", () => {
    expect(resolveTarget(ids(["issn", "0028-0836"]))).toEqual({ kind: "venue", ids: ["0028-0836"] });
  });

  it("picks the first kind in priority order", () => {
    expect(resolveTarget(ids(["ror", "006hf6230"], ["orcid", "0000-0002-1694-233X"]))).toEqual({
      kind: "person",
      ids: ["0000-0002-1694-233X"],
    });
  });

  it("returns null without resolvable identifiers", () => {
    expect(resolveTarget(ids(["wikidata", "Q42"]))).toBeNull();
    expect(resolveTarget([])).toBeNull();
  });
});

describe("extractIdentifiers", () => {
  it("reads a doi.org URL as a doi", () => {
    expect(extractIdentifiers({ id: "https://doi.org/10.1038/nature12373" })).toEqual([
      { scheme: "doi", value: "10.1038/nature12373" },
    ]);
  });
});
