import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EntityView, SourceFailure } from "../api/types";
import { Button } from "./Button";
import { formatCopyDisplay } from "./CopyButton";
import { Tr } from "./DataTable";
import { switchInspectorMode } from "./InspectorPanel";
import { RecordSwitcher } from "./RecordInspector";
import { getRelativeTimeSnapshot, subscribeRelativeTime } from "./RelativeTime";
import { SourceChip } from "./SourceMark";
import { TabGroup, TabPanel, Tabs } from "./Tabs";
import { FailureNote } from "./TraceWaterfall";
import { UnionMatrix } from "./UnionMatrix";
import { SourcesTab } from "../pages/canon/components/SourcesTab";

afterEach(() => {
  vi.useRealTimers();
});

describe("Button (BC-52)", () => {
  it("omits disabled:pointer-events-none and keeps neutral disabled hover classes", () => {
    const expected: Record<"primary" | "secondary" | "ghost" | "link", string> = {
      primary: "disabled:hover:bg-accent",
      secondary: "disabled:hover:bg-surface",
      ghost: "disabled:hover:bg-transparent",
      link: "disabled:hover:no-underline",
    };
    for (const [variant, cls] of Object.entries(expected)) {
      const html = renderToStaticMarkup(
        createElement(Button, { variant: variant as keyof typeof expected, disabled: true }, "Save"),
      );
      expect(html).not.toContain("disabled:pointer-events-none");
      expect(html).toContain("disabled:opacity-50");
      expect(html).toContain(cls);
    }
  });
});

describe("InspectorPanel mode switching (BC-54)", () => {
  it("guards dialog.close() with switchingRef and reopens in the requested mode", () => {
    const calls: string[] = [];
    const dialog = {
      open: true,
      close() {
        calls.push("close");
        dialog.open = false;
      },
      show() {
        calls.push("show");
        dialog.open = true;
      },
      showModal() {
        calls.push("showModal");
        dialog.open = true;
      },
    };
    const switchingRef = { current: false };

    switchInspectorMode(dialog, true, switchingRef);
    expect(switchingRef.current).toBe(true);
    expect(calls).toEqual(["close", "show"]);
    expect(dialog.open).toBe(true);

    switchingRef.current = false;
    switchInspectorMode(dialog, false, switchingRef);
    expect(switchingRef.current).toBe(true);
    expect(calls).toEqual(["close", "show", "close", "showModal"]);
    expect(dialog.open).toBe(true);
  });

  it("does nothing when the dialog is already closed", () => {
    const close = vi.fn();
    const switchingRef = { current: false };
    switchInspectorMode({ open: false, close, show: vi.fn(), showModal: vi.fn() }, true, switchingRef);
    expect(close).not.toHaveBeenCalled();
    expect(switchingRef.current).toBe(false);
  });
});

describe("SourceChip compact (BC-54)", () => {
  it("renders the short code with full title and aria-label when compact", () => {
    const html = renderToStaticMarkup(createElement(SourceChip, { source: "openalex", compact: true }));
    expect(html).toContain('title="OpenAlex"');
    expect(html).toContain('aria-label="OpenAlex"');
    expect(html).toContain("OX");
  });

  it("uses compact SourceChips in UnionMatrix column headers", () => {
    const html = renderToStaticMarkup(
      createElement(UnionMatrix, {
        items: [{ key: "k1", value: "Item", sources: ["openalex"] }],
        sources: ["openalex", "crossref"],
        label: "Union items",
      }),
    );
    expect(html).toContain('aria-label="OpenAlex"');
    expect(html).toContain('aria-label="Crossref"');
  });
});

describe("DataTable Tr (BC-57)", () => {
  it("preserves caller className on clickable rows", () => {
    const html = renderToStaticMarkup(
      createElement(
        "table",
        null,
        createElement(
          "tbody",
          null,
          createElement(Tr, {
            onClick: () => {},
            className: "bg-surface-muted",
            children: createElement("td", null, "row"),
          }),
        ),
      ),
    );
    expect(html).toContain("cursor-pointer hover:bg-surface-muted bg-surface-muted");
  });

  it("keeps caller className without clickable classes when onClick is absent", () => {
    const html = renderToStaticMarkup(
      createElement(
        "table",
        null,
        createElement(
          "tbody",
          null,
          createElement(Tr, {
            className: "opacity-60",
            children: createElement("td", null, "row"),
          }),
        ),
      ),
    );
    expect(html).toContain('class="opacity-60"');
    expect(html).not.toContain("cursor-pointer");
  });
});

describe("CopyButton display parity (BC-59)", () => {
  it("alternates trailing non-breaking space only for active announcements", () => {
    expect(formatCopyDisplay("idle", "Copy", false)).toBe("Copy");
    expect(formatCopyDisplay("idle", "Copy", true)).toBe("Copy");
    expect(formatCopyDisplay("copied", "Copy", false)).toBe("Copied");
    expect(formatCopyDisplay("copied", "Copy", true)).toBe("Copied\u00A0");
    expect(formatCopyDisplay("failed", "Copy", true)).toBe("Copy failed\u00A0");
  });
});

describe("RelativeTime shared clock (BC-60)", () => {
  it("shares one 30s interval across subscribers and cleans up on last unsubscribe", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-19T12:00:00Z"));
    const a = vi.fn();
    const b = vi.fn();

    const unsubA = subscribeRelativeTime(a);
    const unsubB = subscribeRelativeTime(b);
    expect(vi.getTimerCount()).toBe(1);

    vi.advanceTimersByTime(30_000);
    expect(a).toHaveBeenCalledTimes(1);
    expect(b).toHaveBeenCalledTimes(1);
    expect(getRelativeTimeSnapshot().toISOString()).toBe("2026-12-19T12:00:30.000Z");

    unsubA();
    expect(vi.getTimerCount()).toBe(1);
    vi.advanceTimersByTime(30_000);
    expect(a).toHaveBeenCalledTimes(1);
    expect(b).toHaveBeenCalledTimes(2);

    unsubB();
    expect(vi.getTimerCount()).toBe(0);
  });
});

describe("TabGroup ID scoping (BC-61)", () => {
  it("assigns distinct IDs to separate TabGroups with identical tab ids", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        null,
        createElement(
          TabGroup,
          null,
          createElement(Tabs, { label: "Outer", value: "json", onChange: () => {}, tabs: [{ id: "json", label: "JSON" }] }),
          createElement(TabPanel, { id: "json", active: true, children: "outer panel" }),
        ),
        createElement(
          TabGroup,
          null,
          createElement(Tabs, { label: "Inner", value: "json", onChange: () => {}, tabs: [{ id: "json", label: "JSON" }] }),
          createElement(TabPanel, { id: "json", active: true, children: "inner panel" }),
        ),
      ),
    );
    const tabIds = [...html.matchAll(/role="tab"[^>]*|id="([^"]*tab-json)"/g)]
      .map((match) => match[1])
      .filter((value): value is string => value !== undefined);
    expect(tabIds).toHaveLength(2);
    expect(tabIds[0]).not.toBe(tabIds[1]);

    const panelIds = [...html.matchAll(/id="([^"]*json-panel)"/g)].map((match) => match[1]);
    expect(panelIds).toHaveLength(2);
    expect(panelIds[0]).not.toBe(panelIds[1]);
    expect(html).toContain(`aria-controls="${panelIds[0]}"`);
    expect(html).toContain(`aria-controls="${panelIds[1]}"`);
    expect(html).toContain(`aria-labelledby="${tabIds[0]}"`);
    expect(html).toContain(`aria-labelledby="${tabIds[1]}"`);
  });

  it("keeps fallback IDs aligned when rendered standalone without TabGroup", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        null,
        createElement(Tabs, { label: "Standalone", value: "json", onChange: () => {}, tabs: [{ id: "json", label: "JSON" }] }),
        createElement(TabPanel, { id: "json", active: true, children: "panel" }),
      ),
    );
    expect(html).toContain('id="tab-json"');
    expect(html).toContain('aria-controls="json-panel"');
    expect(html).toContain('id="json-panel"');
    expect(html).toContain('aria-labelledby="tab-json"');
  });
});

describe("Multi-record navigation (BC-62)", () => {
  it("renders a switcher in RecordSwitcher when more than one record exists", () => {
    const single = renderToStaticMarkup(
      createElement(RecordSwitcher, { source: "openalex", recordId: "W1", recordIds: ["W1"], onSelectRecord: () => {} }),
    );
    expect(single).toBe("");

    const multi = renderToStaticMarkup(
      createElement(RecordSwitcher, {
        source: "openalex",
        recordId: "W2",
        recordIds: ["W1", "W2", "W3"],
        onSelectRecord: () => {},
      }),
    );
    expect(multi).toContain("W1");
    expect(multi).toContain("W2");
    expect(multi).toContain("W3");
    expect(multi).toMatch(/aria-pressed="true"[^>]*>2 · W2</);
  });

  it("renders buttons for every stored record id in SourcesTab", () => {
    const entity: EntityView = {
      index: 0,
      kind: "work",
      canonical_id: "doi:10.1/example",
      label: "Example",
      query: null,
      identifiers: [],
      sources: [
        {
          source: "openalex",
          title: "OpenAlex",
          record_ids: ["W10", "W20"],
          fetched_at: "2026-12-19T12:00:00Z",
          response_id: null,
          response_url: null,
          cached: false,
        },
      ],
      fields: [
        {
          name: "title",
          label: "Title",
          description: null,
          value: "Example",
          rule: {
            field: "title",
            strategy: "priority",
            comparator: null,
            comparator_doc: null,
            order: ["openalex"],
            follows: null,
            custom: false,
            description: "First",
          },
          chosen: ["openalex"],
          values: { openalex: "Example" },
          conflict: "none",
          dissent: [],
          silent: [],
          items: [],
          fix_at: {},
          empty: false,
          pinned: false,
        },
      ],
      links: [],
      joins: [],
      identity_conflicts: [],
      possible_duplicates: [],
      metrics: {},
      asks: [],
      failures: [],
      warnings: [],
      entity: {},
    };
    const html = renderToStaticMarkup(
      createElement(SourcesTab, { entity, order: ["openalex"], onOpenRecord: () => {} }),
    );
    expect(html).toContain(">W10</button>");
    expect(html).toContain(">W20</button>");
  });
});

describe("Trace failure note", () => {
  const failure: SourceFailure = {
    source: "orcid",
    error_type: "AuthError",
    message: "rejected",
    retryable: false,
    failure_class: "auth",
    owner: "you",
    next_action: "Check the key or token.",
  };

  it("shows the next action under the message", () => {
    const html = renderToStaticMarkup(createElement(FailureNote, { failure }));
    expect(html).toContain('<div class="text-conflict">orcid: rejected</div>');
    expect(html).toContain("<div>Check the key or token.</div>");
  });

  it("shows the message alone for a failure stored before classes existed", () => {
    const html = renderToStaticMarkup(
      createElement(FailureNote, {
        failure: { source: "orcid", error_type: "AuthError", message: "rejected", retryable: false },
      }),
    );
    expect(html).toBe('<div><div class="text-conflict">orcid: rejected</div></div>');
  });
});
