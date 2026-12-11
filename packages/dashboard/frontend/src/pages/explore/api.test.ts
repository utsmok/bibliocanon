import { describe, expect, it } from "vitest";
import { queryFromRequest } from "./api";
import type { RunRequest } from "../../api/types";

function request(overrides: Partial<RunRequest>): RunRequest {
  return {
    client: "openalex",
    resource: "works",
    method: "get",
    args: { id: "W2741809807" },
    refresh: false,
    ...overrides,
  };
}

describe("queryFromRequest", () => {
  it("encodes the submitted call, not later form state", () => {
    expect(queryFromRequest(request({}))).toBe(
      "client=openalex&resource=works&method=get&args=" +
        encodeURIComponent(JSON.stringify({ id: "W2741809807" })),
    );
  });

  it("omits an absent resource and empty args", () => {
    const query = queryFromRequest(request({ resource: null, args: {} }));
    expect(query).toBe("client=openalex&method=get");
  });

  it("carries the cache controls the run used", () => {
    const query = queryFromRequest(request({ refresh: true, max_age_hours: 24 }));
    expect(query).toContain("refresh=1");
    expect(query).toContain("max_age=24");
  });
});
