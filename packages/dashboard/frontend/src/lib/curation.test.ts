import { describe, expect, it } from "vitest";
import type { CardinalityWarningView, DiscrepancyRow, FusionChangeView } from "../api/types";
import {
  cardinalitySentence,
  disagreementSources,
  groupChanges,
  unusedRecordsText,
} from "./curation";

function row(overrides: Partial<DiscrepancyRow>): DiscrepancyRow {
  return {
    index: 0,
    label: "A title",
    kind: "work",
    canonical_id: "w1",
    field: "title",
    level: "conflict",
    chosen: [],
    chosen_value: null,
    values: {},
    dissent: [],
    fix_at: {},
    ...overrides,
  };
}

describe("disagreementSources", () => {
  it("sorts and deduplicates the chosen and dissenting sources", () => {
    expect(
      disagreementSources(row({ chosen: ["crossref", "openalex"], dissent: ["crossref", "orcid"] })),
    ).toEqual(["crossref", "openalex", "orcid"]);
  });

  it("is empty when no source holds a value", () => {
    expect(disagreementSources(row({}))).toEqual([]);
  });
});

describe("cardinalitySentence", () => {
  const warning = (count: number, merged: boolean): CardinalityWarningView => ({
    source: "openalex",
    count,
    record_ids: [],
    merged,
  });

  it("says only the first record was used when the records did not merge", () => {
    const sentence = cardinalitySentence(warning(25, false), "person");
    expect(sentence).toMatch(/OpenAlex.*\b25\b.*person/);
    expect(sentence).toContain("first");
    expect(sentence).not.toContain("merged");
  });

  it("says the values merged when they did", () => {
    const sentence = cardinalitySentence(warning(2, true), "venue");
    expect(sentence).toMatch(/OpenAlex.*\b2\b.*venue/);
    expect(sentence).toContain("merged");
  });
});

describe("unusedRecordsText", () => {
  it("counts the records after the first and pluralizes", () => {
    expect(unusedRecordsText({ source: "openalex", count: 25, record_ids: [], merged: false })).toMatch(
      /^24 more records\b/,
    );
    expect(unusedRecordsText({ source: "openalex", count: 2, record_ids: [], merged: false })).toMatch(
      /^1 more record\b/,
    );
  });
});

describe("groupChanges", () => {
  const change = (canonical_id: string, field: string): FusionChangeView => ({
    canonical_id,
    field,
    before: "a",
    after: "b",
    before_sources: ["crossref"],
    after_sources: ["openalex"],
  });

  it("groups by entity in first-appearance order", () => {
    const grouped = groupChanges([change("w1", "title"), change("w2", "title"), change("w1", "year")]);
    expect(grouped.map((group) => group.canonical_id)).toEqual(["w1", "w2"]);
    expect(grouped[0]!.changes).toHaveLength(2);
    expect(grouped[1]!.changes).toHaveLength(1);
  });

  it("returns nothing for no changes", () => {
    expect(groupChanges([])).toEqual([]);
  });
});
