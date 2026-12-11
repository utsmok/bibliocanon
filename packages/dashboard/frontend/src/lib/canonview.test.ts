import { describe, expect, it } from "vitest";
import {
  affiliations,
  dateText,
  funding,
  institutions,
  licenses,
  locations,
  mergedCountsByYear,
  metricSources,
  orgRef,
  personRef,
  pid,
  sortLocations,
  sourceMetrics,
  topicGroups,
  topics,
  workRefs,
  type LocationView,
} from "./canonview";

describe("pid", () => {
  it("reads a {scheme, value} object", () => {
    expect(pid({ scheme: "doi", value: "10.1/x" })).toEqual({ scheme: "doi", value: "10.1/x" });
  });

  it("rejects anything else", () => {
    expect(pid("doi:10.1/x")).toBeNull();
    expect(pid({ scheme: "doi" })).toBeNull();
    expect(pid(null)).toBeNull();
  });
});

describe("orgRef and personRef", () => {
  it("keep name, ror, and country", () => {
    expect(orgRef({ name: "UiT", ror: "006hf6230", country: "NO" })).toEqual({
      name: "UiT",
      ror: "006hf6230",
      country: "NO",
    });
  });

  it("reject an object with no name and no ror", () => {
    expect(orgRef({ country: "NO" })).toBeNull();
    expect(orgRef("UiT")).toBeNull();
  });

  it("reads an author with affiliations", () => {
    const author = personRef({
      name: "Jane Doe",
      orcid: "0000-0002-1825-0097",
      orcid_pending: true,
      affiliations: [{ name: "UiT", ror: "006hf6230" }],
      orcid_sources: ["openalex"],
    });
    expect(author).toEqual({
      name: "Jane Doe",
      orcid: "0000-0002-1825-0097",
      orcidPending: true,
      affiliations: [{ name: "UiT", ror: "006hf6230", country: null }],
      orcidSources: ["openalex"],
    });
  });
});

describe("dateText", () => {
  it("keeps partial precision", () => {
    expect(dateText({ year: 2021 })).toBe("2021");
    expect(dateText({ year: 2021, month: 5 })).toBe("2021-05");
    expect(dateText({ year: 2021, month: 5, day: 13 })).toBe("2021-05-13");
    expect(dateText({ year: 2021, day: 13 })).toBe("2021");
    expect(dateText({})).toBeNull();
    expect(dateText("2021")).toBeNull();
  });
});

describe("topics and topicGroups", () => {
  it("drops entries without a name", () => {
    expect(topics([{ name: "Machine learning" }, { scheme: "mesh" }, "x"])).toEqual([
      { name: "Machine learning", scheme: null, id: null, score: null, sources: [] },
    ]);
  });

  it("groups by scheme, known schemes first, higher scores first", () => {
    const groups = topicGroups([
      { name: "Zeta", scheme: "zoo", id: null, score: 0.2, sources: [] },
      { name: "Low", scheme: "mesh", id: null, score: 0.1, sources: [] },
      { name: "High", scheme: "mesh", id: null, score: 0.9, sources: [] },
      { name: "No scheme", scheme: null, id: null, score: null, sources: [] },
      { name: "Topic", scheme: "openalex-topic", id: null, score: null, sources: [] },
    ]);
    expect(groups.map((group) => group.scheme)).toEqual(["openalex-topic", "mesh", "zoo", null]);
    expect(groups[1]!.topics.map((topic) => topic.name)).toEqual(["High", "Low"]);
  });
});

describe("licenses", () => {
  it("falls back to spdx when raw is missing", () => {
    expect(licenses([{ raw: "cc-by", spdx: "CC-BY-4.0" }, { spdx: "CC0-1.0" }, { family: "cc-by-nc" }])).toEqual([
      { raw: "cc-by", spdx: "CC-BY-4.0", family: null },
      { raw: "CC0-1.0", spdx: "CC0-1.0", family: null },
    ]);
  });
});

describe("locations and sortLocations", () => {
  const place = (over: {
    url: string;
    kind?: string;
    primary?: boolean;
    best_oa?: boolean;
  }): LocationView => ({
    url: over.url,
    pdf: false,
    kind: over.kind ?? null,
    host: null,
    hostId: null,
    hostOrg: null,
    version: null,
    license: null,
    isOa: null,
    primary: over.primary === true,
    bestOa: over.best_oa === true,
    sources: [],
  });

  it("drops entries without a url and keeps flags", () => {
    const list = locations([
      { url: "https://a", pdf: true, kind: "publisher", best_oa: true },
      { host: "no url" },
      "https://b",
    ]);
    expect(list).toHaveLength(1);
    expect(list[0]).toMatchObject({ url: "https://a", pdf: true, kind: "publisher", bestOa: true });
  });

  it("puts marked and publisher locations first", () => {
    const list = sortLocations([
      place({ url: "https://repo", kind: "repository" }),
      place({ url: "https://pre", kind: "preprint" }),
      place({ url: "https://best", kind: "repository", best_oa: true }),
      place({ url: "https://pub", kind: "publisher" }),
      place({ url: "https://prime", kind: "aggregator", primary: true }),
    ]);
    expect(list.map((entry) => entry.url)).toEqual([
      "https://prime",
      "https://best",
      "https://pub",
      "https://repo",
      "https://pre",
    ]);
  });
});

describe("funding and workRefs", () => {
  it("keeps funding with any of name, ids, or award", () => {
    expect(
      funding([
        { funder_name: "EC", funder_ids: [{ scheme: "ror", value: "00k4n6c32" }], award: "101057699" },
        {},
      ]),
    ).toHaveLength(1);
  });

  it("drops references with no identifying field", () => {
    expect(workRefs([{ doi: "10.1/x" }, { year: 2020 }, { title: "T" }, { ids: [{ scheme: "pmid", value: "1" }] }])).toHaveLength(3);
  });
});

describe("affiliations and institutions", () => {
  it("formats affiliation dates and drops rows without an org", () => {
    const list = affiliations([
      { org: { name: "UiT" }, role: "Professor", relation: "employment", start: { year: 2010 }, end: null },
      { role: "x" },
    ]);
    expect(list).toEqual([{ org: { name: "UiT", ror: null, country: null }, role: "Professor", relation: "employment", start: "2010", end: null, sources: [] }]);
  });

  it("reads the Work.institutions computed field", () => {
    expect(institutions([{ org: { name: "UiT", ror: "006hf6230" }, authors: [0, 2] }])).toEqual([
      { org: { name: "UiT", ror: "006hf6230", country: null }, authors: [0, 2] },
    ]);
  });
});

describe("sourceMetrics and metricSources", () => {
  const metrics = {
    crossref: { cited_by_count: 10, oa_status: "gold", cited_by_count_by_year: { 2020: 4, "2021": "x", 1999: 1 } },
    openalex: { cited_by_count: 12, fwci: 1.2, citation_percentile: 80 },
  };

  it("reads one source's metrics and its year counts", () => {
    const view = sourceMetrics(metrics, "crossref");
    expect(view).toMatchObject({ citedByCount: 10, oaStatus: "gold", accessRight: null });
    expect(view!.countsByYear).toEqual([
      [1999, 1],
      [2020, 4],
    ]);
  });

  it("merges year counts by taking the highest report", () => {
    expect(mergedCountsByYear(metrics, [])).toEqual([
      { year: 1999, count: 1 },
      { year: 2020, count: 4 },
    ]);
  });

  it("orders sources by the strip order, then the rest", () => {
    expect(metricSources(metrics, ["openalex"])).toEqual(["openalex", "crossref"]);
    expect(metricSources(undefined, [])).toEqual([]);
  });
});
