import { describe, expect, it } from "vitest";
import {
  classifyValue,
  formatArgsSummary,
  formatDate,
  formatBytes,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatRelative,
  humanize,
} from "./format";

describe("humanize", () => {
  it("splits snake_case", () => {
    expect(humanize("publication_date")).toBe("Publication date");
  });

  it("splits camelCase", () => {
    expect(humanize("openAccessUrl")).toBe("Open access url");
  });

  it("handles acronyms and separators", () => {
    expect(humanize("id")).toBe("Id");
    expect(humanize("max_age_hours")).toBe("Max age hours");
    expect(humanize("")).toBe("");
  });
});

describe("formatDate", () => {
  it("formats full ISO dates", () => {
    expect(formatDate("2021-05-04T12:00:00Z")).toBe("4 May 2021");
    expect(formatDate("2021-05-04")).toBe("4 May 2021");
  });

  it("keeps partial precision", () => {
    expect(formatDate("2021-05")).toBe("May 2021");
    expect(formatDate("2021")).toBe("2021");
  });
});

describe("formatDateTime", () => {
  it("includes the time", () => {
    expect(formatDateTime("2021-05-04T12:34:00Z")).toBe("4 May 2021, 12:34");
  });

  it("returns unparseable input unchanged", () => {
    expect(formatDateTime("not a date")).toBe("not a date");
  });
});

describe("formatNumber", () => {
  it("groups thousands", () => {
    expect(formatNumber(1234567)).toBe("1,234,567");
    expect(formatNumber(42)).toBe("42");
  });
});

describe("formatBytes", () => {
  it("stays in bytes below 1024", () => {
    expect(formatBytes(950)).toBe("950 B");
  });

  it("scales up", () => {
    expect(formatBytes(2048)).toBe("2.0 kB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });
});

describe("formatDuration", () => {
  it("shows milliseconds below a second", () => {
    expect(formatDuration(850)).toBe("850 ms");
  });

  it("shows seconds with one decimal", () => {
    expect(formatDuration(2400)).toBe("2.4 s");
  });

  it("shows minutes and seconds", () => {
    expect(formatDuration(65_000)).toBe("1 m 05 s");
  });

  it("shows hours and minutes", () => {
    expect(formatDuration(3_725_000)).toBe("1 h 02 m");
  });
});

describe("formatRelative", () => {
  const now = new Date("2026-12-11T12:00:00Z");

  it("says just now for fresh values", () => {
    expect(formatRelative("2026-12-11T11:59:50Z", now)).toBe("just now");
  });

  it("counts minutes, hours, and days", () => {
    expect(formatRelative("2026-12-11T11:30:00Z", now)).toBe("30 m ago");
    expect(formatRelative("2026-12-11T09:30:00Z", now)).toBe("3 h ago");
    expect(formatRelative("2026-12-08T12:00:00Z", now)).toBe("3 d ago");
  });

  it("falls back to a date after a month", () => {
    expect(formatRelative("2026-06-01T12:00:00Z", now)).toBe("1 Jun 2026");
  });
});

describe("classifyValue", () => {
  it("recognises identifiers", () => {
    expect(classifyValue("10.1234/abc.def")).toBe("doi");
    expect(classifyValue("0000-0002-1825-0097")).toBe("orcid");
    expect(classifyValue("02nrwt305")).toBe("ror");
    expect(classifyValue("1234-5678")).toBe("issn");
    expect(classifyValue("2049-3630")).toBe("issn");
  });

  it("recognises urls, emails, and dates", () => {
    expect(classifyValue("https://example.org/x")).toBe("url");
    expect(classifyValue("http://example.org/x")).toBe("url");
    expect(classifyValue("j.doe@example.org")).toBe("email");
    expect(classifyValue("2021-05-04")).toBe("date");
    expect(classifyValue("2021-05")).toBe("date");
    expect(classifyValue("2021")).toBe("date");
  });

  it("marks long text", () => {
    expect(classifyValue("x".repeat(200))).toBe("long");
    expect(classifyValue("line one\nline two")).toBe("long");
    expect(classifyValue(42)).toBe("text");
  });

  it("does not confuse ror with words", () => {
    expect(classifyValue("novel")).toBe("text");
  });
});

describe("formatArgsSummary", () => {
  it("joins pairs", () => {
    expect(formatArgsSummary({ issn: "1234-5678" })).toBe("issn = 1234-5678");
  });

  it("truncates with a count", () => {
    expect(formatArgsSummary({ a: 1, b: 2, c: 3, d: 4 }, 2)).toBe("a = 1, b = 2, +2");
  });

  it("returns empty for no args", () => {
    expect(formatArgsSummary({})).toBe("");
  });
});
