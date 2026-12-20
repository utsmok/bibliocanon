import { useState } from "react";
import { api, errorMessage, post } from "../../api/client";
import { Button } from "../../components/Button";
import { Field } from "../../components/Field";
import { safeUrl } from "../../lib/safeUrl";

interface RateLimitPayload {
  is_grandfathered?: boolean;
  rate_limit?: Record<string, unknown>;
}

interface PdfResult {
  id: string | null;
  doi: string | null;
  title: string | null;
  pdf_url: string | null;
  content_pdf_url: string | null;
}

interface PdfLinksResponse {
  count: number;
  results: PdfResult[];
}

export default function OpenAlexTools() {
  const [rateLimit, setRateLimit] = useState<RateLimitPayload | null>(null);
  const [rateError, setRateError] = useState<string | null>(null);
  const [loadingRate, setLoadingRate] = useState(false);

  const [mode, setMode] = useState<"oql" | "oqo">("oql");
  const [queryText, setQueryText] = useState("works where publication_year > 2024");
  const [queryResult, setQueryResult] = useState<string | null>(null);
  const [queryError, setQueryError] = useState<string | null>(null);
  const [runningQuery, setRunningQuery] = useState(false);

  const [translateResult, setTranslateResult] = useState<string | null>(null);
  const [translateError, setTranslateError] = useState<string | null>(null);
  const [translating, setTranslating] = useState(false);

  const [pdfQuery, setPdfQuery] = useState("");
  const [pdfResults, setPdfResults] = useState<PdfResult[]>([]);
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
      const data = await post<Record<string, unknown>>("/api/openalex/query", {
        mode,
        query: queryText,
        page: 1,
        page_size: 10,
      });
      setQueryResult(JSON.stringify(data, null, 2));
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
          <h2 className="text-label font-semibold">Daily budget (/rate-limit)</h2>
          <Button type="button" size="sm" onClick={() => void refreshBudget()} disabled={loadingRate}>
            {loadingRate ? "Checking..." : "Refresh budget"}
          </Button>
        </div>
        {rateError !== null && (
          <p role="alert" className="mt-2 text-label text-conflict">
            {rateError}
          </p>
        )}
        {rateLimit !== null && (
          <pre className="mt-3 overflow-x-auto rounded-[var(--radius-small)] bg-surface-muted p-3 font-mono text-micro">
            {JSON.stringify(rateLimit, null, 2)}
          </pre>
        )}
      </section>

      <section className="rounded-[var(--radius-base)] border border-border bg-surface p-4">
        <h2 className="text-label font-semibold">OQL / OQO query box</h2>
        <form onSubmit={(event) => void runQuery(event)} className="mt-3 flex flex-col gap-3">
          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              variant={mode === "oql" ? "primary" : "secondary"}
              onClick={() => setMode("oql")}
            >
              OQL
            </Button>
            <Button
              type="button"
              size="sm"
              variant={mode === "oqo" ? "primary" : "secondary"}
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
              {translating ? "Translating..." : "Translate"}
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
        {queryResult !== null && (
          <pre className="mt-3 max-h-96 overflow-auto rounded-[var(--radius-small)] bg-surface-muted p-3 font-mono text-micro">
            {queryResult}
          </pre>
        )}
      </section>

      <section className="rounded-[var(--radius-base)] border border-border bg-surface p-4">
        <h2 className="text-label font-semibold">Open PDF copies (has_content.pdf)</h2>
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
        {pdfResults.length > 0 && (
          <ul className="mt-3 flex flex-col divide-y divide-border">
            {pdfResults.map((item, idx) => {
              const primaryRaw = item.pdf_url ?? item.content_pdf_url;
              const href = primaryRaw ? safeUrl(primaryRaw) : null;
              const contentHref = item.content_pdf_url ? safeUrl(item.content_pdf_url) : null;
              return (
                <li key={item.id ?? idx} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-label font-medium">{item.title ?? item.id ?? "Untitled work"}</p>
                    <p className="font-mono text-micro text-muted">{item.doi ?? item.id ?? ""}</p>
                  </div>
                  <div className="flex gap-2">
                    {href !== null && (
                      <a href={href} target="_blank" rel="noreferrer" className="text-label text-accent underline">
                        Open PDF
                      </a>
                    )}
                    {contentHref !== null && contentHref !== href && (
                      <a href={contentHref} target="_blank" rel="noreferrer" className="text-label text-muted underline">
                        Content copy
                      </a>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
