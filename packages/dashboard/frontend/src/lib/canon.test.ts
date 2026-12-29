import { describe, expect, it } from "vitest";
import type { AskView, EntityRow, EntityView, FieldAgreement, FieldCoverage, FieldView } from "../api/types";
import {
  askOutcome,
  coverageCell,
  coverageGapsCsv,
  discrepancyFields,
  discrepancySources,
  entityWarnings,
  fieldCounts,
  fieldStrip,
  filterDiscrepancies,
  filterEntityRows,
  filterFields,
  groupAsksByRound,
  groupDiscrepancies,
  markState,
  parseIdentifiers,
  sortAgreement,
  sortEntityRows,
  sortUnionItems,
  traceTimeline,
  type DiscrepancyRow,
} from "./canon";

function field(overrides: Partial<FieldView>): FieldView {
  const base: FieldView = {
    name: "title",
    label: "Title",
    description: null,
    value: "A title",
    pinned: false,
    rule: {
      field: "title",
      strategy: "authority",
      comparator: null,
      comparator_doc: null,
      order: ["crossref", "openalex"],
      follows: null,
      custom: false,
      description: "Crossref's value wins.",
    },
    chosen: ["crossref"],
    values: { crossref: "A title", openalex: "A title" },
    conflict: "none",
    dissent: [],
    silent: [],
    items: [],
    fix_at: {},
    empty: false,
  };
  return { ...base, ...overrides };
}

function ask(overrides: Partial<AskView>): AskView {
  return {
    round: 1,
    source: "crossref",
    pids: ["doi:10.1038/s41467-019-10468-7"],
    found: {},
    not_found: [],
    failures: [],
    started_at: "2026-12-11T11:00:00.000Z",
    duration_ms: 500,
    cached: false,
    response_ids: [],
    ...overrides,
  };
}

describe("markState", () => {
  const f = field({
    chosen: ["crossref"],
    values: { crossref: "a", openalex: "b" },
    dissent: ["openalex"],
    silent: ["datacite"],
    conflict: "conflict",
  });

  it("ranks chosen over dissent, values, silent, absent", () => {
    expect(markState(f, "crossref")).toBe("chosen");
    expect(markState(f, "openalex")).toBe("conflict");
    expect(markState(f, "datacite")).toBe("silent");
    expect(markState(f, "orcid")).toBe("absent");
  });

  it("uses the field level for dissenting sources", () => {
    const minor = field({ conflict: "minor", dissent: ["openalex"], chosen: ["crossref"] });
    expect(markState(minor, "openalex")).toBe("minor");
  });

  it("marks a source that listed a union item as agreeing", () => {
    const union = field({
      chosen: [],
      dissent: [],
      values: {},
      items: [{ key: "a", value: { name: "A" }, sources: ["crossref"] }],
    });
    expect(markState(union, "crossref")).toBe("agree");
    expect(markState(union, "openalex")).toBe("absent");
  });

  it("builds the strip in the given order", () => {
    const entries = fieldStrip(f, ["openalex", "crossref", "datacite"]);
    expect(entries.map((entry) => entry.state)).toEqual(["conflict", "chosen", "silent"]);
  });
});

describe("field filters", () => {
  const fields = [
    field({ name: "title", label: "Title", conflict: "conflict", dissent: ["openalex"] }),
    field({ name: "issued", label: "Issued", conflict: "minor", dissent: ["openalex"] }),
    field({ name: "abstract", label: "Abstract", value: null, chosen: [], empty: true }),
    field({ name: "volume", label: "Volume" }),
  ];

  it("counts the toolbar segments", () => {
    expect(fieldCounts(fields)).toEqual({ all: 4, differs: 2, conflicts: 1, empty: 1 });
  });

  it("filters by segment and search", () => {
    expect(filterFields(fields, "differs", "", false).map((f) => f.name)).toEqual(["title", "issued"]);
    expect(filterFields(fields, "conflicts", "", false).map((f) => f.name)).toEqual(["title"]);
    expect(filterFields(fields, "empty", "", true).map((f) => f.name)).toEqual(["abstract"]);
    expect(filterFields(fields, "all", "tit", false).map((f) => f.name)).toEqual(["title"]);
    expect(filterFields(fields, "all", "", true).map((f) => f.name)).toEqual(["title", "issued", "volume"]);
  });
});

describe("entity rows", () => {
  const rows: EntityRow[] = [
    { index: 0, kind: "work", canonical_id: "doi:10.2/a", label: "Beta", query: "doi:10.2/a", sources: ["crossref"], conflicts: 0, minor: 1, failures: 0 },
    { index: 1, kind: "work", canonical_id: "doi:10.2/b", label: "Alpha", query: null, sources: ["crossref", "openalex"], conflicts: 3, minor: 0, failures: 1 },
  ];

  it("filters over label, canonical id, and query", () => {
    expect(filterEntityRows(rows, "alpha")).toHaveLength(1);
    expect(filterEntityRows(rows, "10.2/b")).toHaveLength(1);
    expect(filterEntityRows(rows, "doi:10.2/a")).toHaveLength(1);
    expect(filterEntityRows(rows, "")).toHaveLength(2);
  });

  it("sorts by conflicts desc by default use, and by label", () => {
    expect(sortEntityRows(rows, "conflicts", "desc")[0]!.label).toBe("Alpha");
    expect(sortEntityRows(rows, "label", "asc")[0]!.label).toBe("Alpha");
    expect(sortEntityRows(rows, "sources", "desc")[0]!.sources).toHaveLength(2);
  });
});

describe("agreement", () => {
  function agreement(field: string, compared: number, agreed: number): FieldAgreement {
    return { field, compared, agreed, minor: 0, conflict: compared - agreed, pairs: [] };
  }

  it("sorts lowest agreement first and never-compared last", () => {
    const sorted = sortAgreement([agreement("title", 10, 9), agreement("type", 10, 2), agreement("volume", 0, 0)]);
    expect(sorted.map((row) => row.field)).toEqual(["type", "title", "volume"]);
  });
});

describe("coverage", () => {
  const coverage: FieldCoverage = {
    field: "venue",
    entities: 5,
    by_source: { crossref: 4, openalex: 2 },
    records_by_source: { crossref: 4, openalex: 3 },
  };

  it("reads the cell counts", () => {
    expect(coverageCell(coverage, "crossref")).toEqual({ have: 4, of: 4 });
    expect(coverageCell(coverage, "openalex")).toEqual({ have: 2, of: 3 });
    expect(coverageCell(coverage, "datacite")).toEqual({ have: 0, of: 0 });
  });

  it("writes the gaps CSV, skipping sources without a gap", () => {
    const csv = coverageGapsCsv([coverage], ["crossref", "openalex", "datacite"]);
    expect(csv).toBe("field,source,entities_without_value\nvenue,crossref,1\nvenue,openalex,3\nvenue,datacite,5\n");
  });

  it("escapes CSV cells", () => {
    const csv = coverageGapsCsv([{ ...coverage, field: 'venue, "print"' }], ["openalex"]);
    expect(csv).toContain('"venue, ""print""",openalex,3');
  });
});

describe("discrepancies", () => {
  function row(overrides: Partial<DiscrepancyRow>): DiscrepancyRow {
    return {
      index: 0,
      label: "A work",
      kind: "work",
      canonical_id: "doi:10.1/a",
      field: "venue",
      level: "conflict",
      chosen: ["crossref"],
      chosen_value: "Nature",
      values: { crossref: "Nature", openalex: "Nat" },
      dissent: ["openalex"],
      fix_at: {},
      ...overrides,
    };
  }

  const rows = [
    row({ field: "venue", level: "conflict" }),
    row({ index: 1, field: "issued", level: "minor" }),
    row({ index: 2, field: "venue", level: "minor" }),
  ];

  it("filters by level, field, and dissenting source", () => {
    expect(filterDiscrepancies(rows, { level: "conflicts", field: null, source: null })).toHaveLength(1);
    expect(filterDiscrepancies(rows, { level: "conflicts_minor", field: "venue", source: null })).toHaveLength(2);
    expect(filterDiscrepancies(rows, { level: "conflicts_minor", field: null, source: "openalex" })).toHaveLength(3);
  });

  it("groups by field in first-appearance order", () => {
    expect(groupDiscrepancies(rows).map((group) => [group.field, group.rows.length])).toEqual([
      ["venue", 2],
      ["issued", 1],
    ]);
  });

  it("lists distinct fields and dissenting sources once", () => {
    expect(discrepancyFields(rows)).toEqual(["venue", "issued"]);
    expect(discrepancySources(rows)).toEqual(["openalex"]);
  });
});

describe("entity warnings", () => {
  const entity = {
    kind: "person",
    query: "orcid:0000-0002-1825-0097",
    sources: [
      { source: "openalex", record_ids: ["A1", "A2", "A3"] },
      { source: "orcid", record_ids: ["0000-0002-1825-0097"] },
    ],
    identity_conflicts: [{ scheme: "orcid", values: ["a", "b"], records: [] }],
    possible_duplicates: [{ canonical_id: "orcid:9", rule: "name+affiliation" }],
    failures: [{ source: "wikidata", error_type: "TimeoutError", message: "Timeout after 120 s", retryable: true }],
  } as unknown as EntityView;

  it("lists conflicts, duplicates, many records, and failures in order", () => {
    const warnings = entityWarnings(entity);
    expect(warnings).toHaveLength(4);
    expect(warnings[0]!.see).toBe("identity");
    expect(warnings[0]!.text).toContain("different orcid values (a, b)");
    expect(warnings[1]!.text).toContain("name+affiliation");
    expect(warnings[2]!.text).toBe(
      "OpenAlex has 3 author records in this entity, where one is expected; shared identifiers joined them. See Identity.",
    );
    expect(warnings[3]!.see).toBe("trace");
    expect(warnings[3]!.text).toContain("Wikidata failed: Timeout after 120 s");
  });

  it("skips the many-records warning for kinds where several are expected", () => {
    const organization = { ...entity, kind: "organization", identity_conflicts: [], possible_duplicates: [], failures: [] } as unknown as EntityView;
    expect(entityWarnings(organization)).toHaveLength(0);
  });

  it("skips the many-records warning for a source the fusion cardinality warning covers", () => {
    const fused = {
      ...entity,
      identity_conflicts: [],
      possible_duplicates: [],
      failures: [],
      warnings: [{ source: "openalex", count: 3, record_ids: ["A1", "A2", "A3"], merged: true }],
    } as unknown as EntityView;
    expect(entityWarnings(fused)).toHaveLength(0);
  });
});

describe("trace", () => {
  const asks = [
    ask({ source: "crossref", started_at: "2026-12-11T11:00:00.000Z", duration_ms: 500, found: { "doi:10.1/a": ["crossref:10.1/a"] } }),
    ask({ source: "openalex", round: 1, started_at: "2026-12-11T11:00:00.200Z", duration_ms: 300, not_found: ["doi:10.1/a"] }),
    ask({ source: "orcid", round: 2, pids: ["orcid:0000-0002-1825-0097"], started_at: "2026-12-11T11:00:01.000Z", duration_ms: 100, failures: [{ error_type: "HTTPStatusError", status_code: 503 }] }),
  ];

  it("groups asks by round with the asking note", () => {
    const rounds = groupAsksByRound(asks);
    expect(rounds).toHaveLength(2);
    expect(rounds[0]!.note).toBe("asked with the DOI");
    expect(rounds[1]!.note).toBe("asked with identifiers found in round 1");
  });

  it("spans the shared time axis over every ask", () => {
    const timeline = traceTimeline(asks);
    expect(timeline.start).toBe(Date.parse("2026-12-11T11:00:00.000Z"));
    expect(timeline.length).toBe(1100);
  });

  it("words the outcome of each ask", () => {
    expect(askOutcome(asks[0]!)).toBe("Found 1 record");
    expect(askOutcome(asks[1]!)).toBe("1 not found");
    expect(askOutcome(asks[2]!)).toBe("Failed: HTTPStatusError 503");
  });

  it("counts the identifiers a source reached through another one", () => {
    expect(askOutcome({ ...asks[0]!, identifier_used: { "doi:10.1/x": "pmcid:PMC1" } })).toBe(
      "Found 1 record, 1 reached through another identifier",
    );
  });

  it("names the class of a failure and keeps the exception in brackets", () => {
    const failure = {
      source: "orcid",
      error_type: "AuthError",
      message: "rejected",
      retryable: false,
      failure_class: "auth",
      owner: "you",
      next_action: "Check the key.",
    };
    expect(askOutcome(ask({ source: "orcid", failures: [failure] }))).toBe("Failed: auth (AuthError)");
    expect(askOutcome(ask({ source: "orcid", failures: [{ ...failure, status_code: 403 }] }))).toBe(
      "Failed: auth (AuthError 403)",
    );
  });
});

describe("union items", () => {
  it("sorts most sources first and keeps ties stable", () => {
    const sorted = sortUnionItems([
      { key: "b", value: "B", sources: ["crossref"] },
      { key: "a", value: "A", sources: ["crossref", "openalex"] },
      { key: "c", value: "C", sources: ["orcid"] },
    ]);
    expect(sorted.map((item) => item.key)).toEqual(["a", "b", "c"]);
  });
});

describe("parseIdentifiers", () => {
  it("splits on newlines and commas, trims, and deduplicates", () => {
    const parsed = parseIdentifiers("10.1038/a\n 10.1038/B , 10.1038/a,,\n10.1038/c");
    expect(parsed.ids).toEqual(["10.1038/a", "10.1038/B", "10.1038/c"]);
    expect(parsed.duplicatesRemoved).toBe(1);
  });
});
