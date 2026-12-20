import { useState } from "react";
import { api, errorMessage, post } from "../../api/client";
import { Button } from "../../components/Button";
import { EmptyState } from "../../components/EmptyState";
import { Field } from "../../components/Field";
import { Table, Td, Th, Thead, Tr } from "../../components/DataTable";
import { safeUrl } from "../../lib/safeUrl";

type RateLimitPayload = Record<string, unknown>;
type QueryPayload = Record<string, unknown>;

interface PdfResult {
  id: string | null;
  doi: string | null;
  title: string | null;
  pdf_url: string | null;
}

interface PdfLinksResponse {
  count: number;
  results: PdfResult[];
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

/** "$0.0021" for small values, "$1.00" above one dollar, "$0" for free. */
function formatUsd(value: unknown): string | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  if (value === 0) return "$0";
  return value >= 1 ? `$${value.toFixed(2)}` : `$${value.toFixed(4)}`;
}

/** 6205 s becomes "1 h 43 min". */
function formatDuration(seconds: unknown): string | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return null;
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`;
}

const PER_SECOND_LABELS: Record<string, string> = {
  all_requests: "All requests",
  searches_with_more_than_5_boolean_operators: "Searches with more than 5 boolean operators",
  filters_with_more_than_10_topic_or_concept_ids: "Filters with more than 10 topic or concept ids",
  semantic_search: "Semantic searches",
};

/** OpenAlex's snake_case keys in readable form. */
function readableKey(key: string): string {
  const known = PER_SECOND_LABELS[key];
  if (known !== undefined) return known;
  const text = key.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The response body the user can fall back to, closed by default. */
function RawResponse({ payload }: { payload: unknown }) {
  return (
    <details className="mt-3">
      <summary className="cursor-pointer text-label text-muted">Raw response</summary>
      <pre className="mt-2 max-h-96 overflow-auto rounded-[var(--radius-small)] bg-surface-muted p-3 font-mono text-micro">
        {JSON.stringify(payload, null, 2)}
      </pre>
    </details>
  );
}

/** The rate-limit body as plain numbers; falls back to the raw body when OpenAlex changes the shape. */
function BudgetSummary({ data }: { data: RateLimitPayload }) {
  const limits = asRecord(data.rate_limit);
  const budget = typeof limits.daily_budget_usd === "number" ? limits.daily_budget_usd : null;
  const used = typeof limits.daily_used_usd === "number" ? limits.daily_used_usd : null;
  const remaining = typeof limits.daily_remaining_usd === "number" ? limits.daily_remaining_usd : null;
  const prepaidBalance = typeof limits.prepaid_balance_usd === "number" ? limits.prepaid_balance_usd : null;
  const prepaidRemaining =
    typeof limits.prepaid_remaining_usd === "number" ? limits.prepaid_remaining_usd : null;
  const resetsAt = typeof limits.resets_at === "string" ? new Date(limits.resets_at) : null;
  const resetsValid = resetsAt !== null && !Number.isNaN(resetsAt.getTime());
  const resetsIn = formatDuration(limits.resets_in_seconds);
  const perSecond = Object.entries(asRecord(limits.per_second_limits)).filter(
    (entry): entry is [string, number] => typeof entry[1] === "number",
  );
  const endpointCosts = Object.entries(asRecord(limits.endpoint_costs_usd)).filter(
    (entry): entry is [string, number] => typeof entry[1] === "number",
  );

  const spent = [formatUsd(used), formatUsd(budget)].every((part) => part !== null)
    ? `${formatUsd(used)} of ${formatUsd(budget)} used today`
    : null;
  const left = remaining !== null ? `${formatUsd(remaining)} left` : null;
  const numbers = [spent, left].filter((part) => part !== null);
  const resetText =
    resetsValid || resetsIn !== null
      ? `Resets at ${resetsValid ? resetsAt.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "the next window"}${resetsIn !== null ? ` (in ${resetsIn})` : ""}.`
      : null;

  let prepaid: string | null = null;
  if (prepaidBalance !== null && prepaidBalance !== 0) {
    prepaid = `Prepaid balance: ${formatUsd(prepaidBalance)}`;
    if (prepaidRemaining !== null && prepaidRemaining !== prepaidBalance) {
      prepaid += `, ${formatUsd(prepaidRemaining)} left`;
    }
  } else if (prepaidRemaining !== null && prepaidRemaining !== 0) {
    prepaid = `Prepaid left: ${formatUsd(prepaidRemaining)}`;
  }

  const low = budget !== null && remaining !== null && remaining < 0.1 * budget;
  const readable = numbers.length > 0 || resetText !== null || prepaid !== null || perSecond.length > 0 || endpointCosts.length > 0;
  if (!readable) {
    return (
      <pre className="mt-3 max-h-96 overflow-auto rounded-[var(--radius-small)] bg-surface-muted p-3 font-mono text-micro">
        {JSON.stringify(data, null, 2)}
      </pre>
    );
  }

  return (
    <div className="mt-3">
      {(numbers.length > 0 || resetText !== null) && (
        <p className={`text-body ${low ? "font-medium text-conflict" : ""}`}>
          {[
            numbers.length > 0 ? `${numbers.join(", ")}.` : null,
            resetText,
          ].filter((part) => part !== null).join(" ")}
        </p>
      )}
      {prepaid !== null && <p className="mt-1 text-body text-muted">{prepaid}</p>}
      {low && <p className="mt-1 text-label text-conflict">Less than 10% of today's budget is left.</p>}
      {perSecond.length > 0 && (
        <div className="mt-4 max-w-xl">
          <h3 className="text-label font-medium">Per-second limits</h3>
          <Table dense>
            <Thead>
              <Tr>
                <Th scope="col">Limit</Th>
                <Th scope="col" className="text-right">Per second</Th>
              </Tr>
            </Thead>
            <tbody>
              {perSecond.map(([key, value]) => (
                <Tr key={key}>
                  <Td>{readableKey(key)}</Td>
                  <Td className="text-right tabular-nums">{value}</Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
      {endpointCosts.length > 0 && (
        <div className="mt-4 max-w-xl">
          <h3 className="text-label font-medium">Costs per call</h3>
          <Table dense>
            <Thead>
              <Tr>
                <Th scope="col">Endpoint</Th>
                <Th scope="col" className="text-right">Cost</Th>
              </Tr>
            </Thead>
            <tbody>
              {endpointCosts.map(([key, value]) => (
                <Tr key={key}>
                  <Td>{readableKey(key)}</Td>
                  <Td className="text-right tabular-nums">{formatUsd(value)}</Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
      <RawResponse payload={data} />
    </div>
  );
}

const resultTitle = (row: Record<string, unknown>): string | null => {
  for (const key of ["display_name", "title"] as const) {
    if (typeof row[key] === "string" && row[key] !== "") return row[key];
  }
  return null;
};

const resultDoi = (row: Record<string, unknown>): string | null =>
  typeof row.doi === "string" ? row.doi.replace(/^https?:\/\/doi\.org\//, "") : null;

const resultId = (row: Record<string, unknown>): string | null => {
  if (typeof row.id !== "string") return null;
  const bare = row.id.replace(/^https?:\/\/openalex\.org\//, "");
  return bare === "" ? null : bare;
};

/** One OpenAlex query response: a results table plus the raw body. */
function QueryResults({ data }: { data: QueryPayload }) {
  const metaCount = asRecord(data.meta).count;
  const count = typeof metaCount === "number" ? metaCount : null;
  const rows = (Array.isArray(data.results) ? data.results : []).map(asRecord);
  const readable = rows.some(
    (row) =>
      resultTitle(row) !== null ||
      typeof row.publication_year === "number" ||
      resultDoi(row) !== null,
  );

  return (
    <div className="mt-3">
      {count !== null && (
        <p className="text-label">{count.toLocaleString()} results; this page shows the first {rows.length}.</p>
      )}
      {rows.length === 0 ? (
        <p className="mt-2 text-label text-muted">No results for this query.</p>
      ) : readable ? (
        <div className="mt-2">
          <Table dense>
            <Thead>
              <Tr>
                <Th scope="col">Title</Th>
                <Th scope="col" className="text-right">Year</Th>
                <Th scope="col">DOI</Th>
              </Tr>
            </Thead>
            <tbody>
              {rows.map((row, index) => (
                <Tr key={resultId(row) ?? index}>
                  <Td className="max-w-md truncate">{resultTitle(row) ?? resultId(row) ?? "Untitled"}</Td>
                  <Td className="text-right tabular-nums">
                    {typeof row.publication_year === "number" ? row.publication_year : ""}
                  </Td>
                  <Td className="font-mono text-micro">{resultDoi(row) ?? ""}</Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </div>
      ) : null}
      <RawResponse payload={data} />
    </div>
  );
}

export default function OpenAlexTools() {
  const [rateLimit, setRateLimit] = useState<RateLimitPayload | null>(null);
  const [rateError, setRateError] = useState<string | null>(null);
  const [loadingRate, setLoadingRate] = useState(false);

  const [mode, setMode] = useState<"oql" | "oqo">("oql");
  const [queryText, setQueryText] = useState("works where publication_year > 2024");
  const [queryResult, setQueryResult] = useState<QueryPayload | null>(null);
  const [queryError, setQueryError] = useState<string | null>(null);
  const [runningQuery, setRunningQuery] = useState(false);

  const [translateResult, setTranslateResult] = useState<string | null>(null);
  const [translateError, setTranslateError] = useState<string | null>(null);
  const [translating, setTranslating] = useState(false);

  const [pdfQuery, setPdfQuery] = useState("");
  const [pdfResults, setPdfResults] = useState<PdfResult[] | null>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [loadingPdfs, setLoadingPdfs] = useState(false);

  async function refreshBudget() {
    setLoadingRate(true);
    setRateError(null);
    try {
      const data = await api<RateLimitPayload>("/api/openalex/rate-limit");
      setRateLimit(data);
    } catch (cause) {
      setRateError(errorMessage(cause));
    } finally {
      setLoadingRate(false);
    }
  }

  async function runQuery(event: React.FormEvent) {
    event.preventDefault();
    setRunningQuery(true);
    setQueryError(null);
    setQueryResult(null);
    try {
      const data = await post<QueryPayload>("/api/openalex/query", {
        mode,
        query: queryText,
        page: 1,
        page_size: 10,
      });
      setQueryResult(data);
    } catch (cause) {
      setQueryError(errorMessage(cause));
    } finally {
      setRunningQuery(false);
    }
  }

  async function translateQuery() {
    setTranslating(true);
    setTranslateError(null);
    setTranslateResult(null);
    try {
      const data = await post<Record<string, unknown>>("/api/openalex/translate", {
        mode,
        query: queryText,
      });
      setTranslateResult(JSON.stringify(data, null, 2));
    } catch (cause) {
      setTranslateError(errorMessage(cause));
    } finally {
      setTranslating(false);
    }
  }

  async function searchPdfs(event: React.FormEvent) {
    event.preventDefault();
    setLoadingPdfs(true);
    setPdfError(null);
    try {
      const params = new URLSearchParams({ page_size: "10" });
      if (pdfQuery.trim()) params.set("q", pdfQuery.trim());
      const data = await api<PdfLinksResponse>(`/api/openalex/pdf-links?${params.toString()}`);
      setPdfResults(data.results);
    } catch (cause) {
      setPdfError(errorMessage(cause));
    } finally {
      setLoadingPdfs(false);
    }
  }

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6">
      <header>
        <h1 className="font-[family-name:var(--font-display)] text-page font-semibold tracking-[-0.025em]">
          OpenAlex tools
        </h1>
        <p className="text-body text-muted">
          Check the daily OpenAlex budget, run OQL or OQO queries, and browse works with open PDF copies.
        </p>
      </header>

      <section className="rounded-[var(--radius-base)] border border-border bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-label font-semibold">Daily budget</h2>
          <Button type="button" size="sm" onClick={() => void refreshBudget()} disabled={loadingRate}>
            {loadingRate ? "Checking..." : "Refresh budget"}
          </Button>
        </div>
        {rateError !== null && (
          <p role="alert" className="mt-2 text-label text-conflict">
            {rateError}
          </p>
        )}
        {rateLimit !== null && <BudgetSummary data={rateLimit} />}
      </section>

      <section className="rounded-[var(--radius-base)] border border-border bg-surface p-4">
        <h2 className="text-label font-semibold">OpenAlex query</h2>
        <form onSubmit={(event) => void runQuery(event)} className="mt-3 flex flex-col gap-3">
          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              variant={mode === "oql" ? "primary" : "secondary"}
              aria-pressed={mode === "oql"}
              onClick={() => setMode("oql")}
            >
              OQL
            </Button>
            <Button
              type="button"
              size="sm"
              variant={mode === "oqo" ? "primary" : "secondary"}
              aria-pressed={mode === "oqo"}
              onClick={() => setMode("oqo")}
            >
              OQO
            </Button>
          </div>
          <Field label={mode === "oql" ? "OQL query" : "OQO JSON object"}>
            <textarea
              value={queryText}
              onChange={(event) => setQueryText(event.target.value)}
              rows={4}
              className="w-full rounded-[var(--radius-base)] border border-border bg-surface px-3 py-2 font-mono text-label text-text"
            />
          </Field>
          <div className="flex gap-2">
            <Button type="submit" variant="primary" size="sm" disabled={runningQuery}>
              {runningQuery ? "Running..." : "Run query"}
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => void translateQuery()}
              disabled={translating || runningQuery}
            >
              {translating ? "Translating..." : mode === "oql" ? "Translate to OQO" : "Translate to OQL"}
            </Button>
          </div>
        </form>
        {queryError !== null && (
          <p role="alert" className="mt-2 text-label text-conflict">
            {queryError}
          </p>
        )}
        {translateError !== null && (
          <p role="alert" className="mt-2 text-label text-conflict">
            {translateError}
          </p>
        )}
        {translateResult !== null && (
          <div className="mt-3">
            <h3 className="text-label font-medium">Translated form</h3>
            <pre className="mt-1 overflow-x-auto rounded-[var(--radius-small)] bg-surface-muted p-3 font-mono text-micro">
              {translateResult}
            </pre>
          </div>
        )}
        {queryResult !== null && <QueryResults data={queryResult} />}
      </section>

      <section className="rounded-[var(--radius-base)] border border-border bg-surface p-4">
        <h2 className="text-label font-semibold">Works with open PDF copies</h2>
        <form onSubmit={(event) => void searchPdfs(event)} className="mt-3 flex flex-wrap items-end gap-2">
          <div className="min-w-64 flex-1">
            <Field label="Optional search query">
              <input
                value={pdfQuery}
                onChange={(event) => setPdfQuery(event.target.value)}
                placeholder="e.g. open science"
                className="h-9 w-full rounded-[var(--radius-base)] border border-border bg-surface px-3 text-label text-text"
              />
            </Field>
          </div>
          <Button type="submit" variant="primary" size="sm" disabled={loadingPdfs}>
            {loadingPdfs ? "Searching..." : "Find PDFs"}
          </Button>
        </form>
        {pdfError !== null && (
          <p role="alert" className="mt-2 text-label text-conflict">
            {pdfError}
          </p>
        )}
        {pdfResults !== null && pdfResults.length === 0 && (
          <div className="mt-3">
            <EmptyState message="No matching works with an open PDF copy. Try another search, or leave it empty to browse." />
          </div>
        )}
        {pdfResults !== null && pdfResults.length > 0 && (
          <ul className="mt-3 flex flex-col divide-y divide-border">
            {pdfResults.map((item, idx) => {
              const href = item.pdf_url ? safeUrl(item.pdf_url) : null;
              return (
                <li key={item.id ?? idx} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-label font-medium">{item.title ?? item.id ?? "Untitled work"}</p>
                    <p className="font-mono text-micro text-muted">{item.doi ?? item.id ?? ""}</p>
                  </div>
                  {href !== null && (
                    <a href={href} target="_blank" rel="noreferrer" className="text-label text-accent underline">
                      Open PDF
                    </a>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
