import { describe, expect, it } from "vitest";
import { isHttpUrl, safeUrl } from "./safeUrl";

describe("safeUrl", () => {
  it("accepts https and http", () => {
    expect(safeUrl("https://doi.org/10.7717/peerj.4375")).toBe("https://doi.org/10.7717/peerj.4375");
    expect(safeUrl("http://example.org/a")).toBe("http://example.org/a");
  });

  it("trims surrounding whitespace", () => {
    expect(safeUrl("  https://example.org/x \n")).toBe("https://example.org/x");
  });

  it("rejects script and data URLs", () => {
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    expect(safeUrl("data:text/html,<h1>hi</h1>")).toBeNull();
    expect(safeUrl("vbscript:x")).toBeNull();
  });

  it("rejects bare identifiers and garbage", () => {
    expect(safeUrl("10.7717/peerj.4375")).toBeNull();
    expect(safeUrl("")).toBeNull();
    expect(safeUrl("not a url")).toBeNull();
  });

  it("rejects scheme lookalikes that URL parsing would miss", () => {
    expect(safeUrl("java\u0000script:alert(1)")).toBeNull();
  });

  it("isHttpUrl agrees with safeUrl", () => {
    expect(isHttpUrl("https://example.org")).toBe(true);
    expect(isHttpUrl("javascript:alert(1)")).toBe(false);
  });
});
