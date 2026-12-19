import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Trash2 } from "lucide-react";
import { errorMessage } from "../../api/client";
import {
  useCanonRuns,
  useDeleteCanonRun,
  useDeleteRun,
  useRuns,
} from "../../api/hooks";
import type { CanonRunSummary, RunSummary } from "../../api/types";
import { formatArgsSummary, formatNumber } from "../../lib/format";
import { sourceInfo } from "../../lib/sources";
import { Button } from "../../components/Button";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { EmptyState } from "../../components/EmptyState";
import { ErrorState } from "../../components/ErrorState";
import { Input } from "../../components/Input";
import { SkeletonRows } from "../../components/Skeleton";
import { Table, TableWrap, Td, Th, Thead, Tr } from "../../components/DataTable";
import { RelativeTime } from "../../components/RelativeTime";
import { TabGroup, TabPanel, Tabs } from "../../components/Tabs";

/** Past client runs and canon runs, newest first. */
export default function History() {
  const [searchParams] = useSearchParams();
  const tab = searchParams.get("tab") === "canon" ? "canon" : "client";

  return (
    <section className="flex flex-col gap-4">
      <header>
        <h1 className="font-[family-name:var(--font-display)] text-page font-bold tracking-[-0.025em]">History</h1>
        <p className="mt-1 max-w-prose text-label text-muted">
          Every client call and canon resolution the dashboard has made.
        </p>
      </header>
      <TabGroup>
        <Tabs
          label="History views"
          param="tab"
          value={tab}
          onChange={() => {}}
          tabs={[
            { id: "client", label: "Client runs" },
            { id: "canon", label: "Canon runs" },
          ]}
        />
        <TabPanel id="client" active={tab === "client"}>
          {tab === "client" && <ClientRuns />}
        </TabPanel>
        <TabPanel id="canon" active={tab === "canon"}>
          {tab === "canon" && <CanonRunsTable />}
        </TabPanel>
      </TabGroup>
    </section>
  );
}

/**
 * Click handler for the row's primary link: plain clicks navigate in the
 * router; Cmd/Ctrl/middle clicks let the browser open a new tab, and stop
 * the event so the row's own click handler does not also navigate.
 */
function linkClick(navigate: (url: string) => void, url: string) {
  return (event: React.MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
      event.stopPropagation();
      return;
    }
    event.preventDefault();
    navigate(url);
  };
}

function ClientRuns() {
  const navigate = useNavigate();
  const runs = useRuns();
  const remove = useDeleteRun();
  const [pending, setPending] = useState<RunSummary | null>(null);
  const [query, setQuery] = useState("");

  if (runs.isError) return <ErrorState problem="Runs could not be loaded" error={runs.error} onRetry={() => void runs.refetch()} />;
  if (runs.isPending) return <SkeletonRows rows={6} />;

  const needle = query.trim().toLowerCase();
  const rows = runs.data.pages.flat().filter((run) =>
    matchesNeedle(needle, [callName(run), formatArgsSummary(run.args), run.status]),
  );
  if (runs.data.pages.flat().length === 0) {
    return (
      <EmptyState
        message="No runs yet. Call a client method on the Explore page and it will appear here."
        action={{ label: "Open Explore", onClick: () => void navigate("/explore") }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <Input
        type="search"
        value={query}
        placeholder="Filter by call, arguments, or status"
        aria-label="Filter client runs"
        className="max-w-sm"
        onChange={(event) => setQuery(event.target.value)}
      />
      {rows.length === 0 ? (
        <EmptyState
          message={`No run matches “${query}”.`}
          action={{ label: "Reset filter", onClick: () => setQuery("") }}
        />
      ) : (
        <TableWrap label="Client runs">
          <Table>
            <Thead>
              <tr>
                <Th scope="col" className="w-28">When</Th>
                <Th scope="col">Call</Th>
                <Th scope="col">Arguments</Th>
                <Th scope="col" className="text-right">Items</Th>
                <Th scope="col">Cache</Th>
                <Th scope="col">Status</Th>
                <Th scope="col" className="w-10"><span className="sr-only">Delete</span></Th>
              </tr>
            </Thead>
            <tbody>
              {rows.map((run) => (
                <Tr key={run.id} onClick={() => void navigate(`/explore/runs/${run.id}`)}>
                  <Td><RelativeTime date={run.started_at} /></Td>
                  <Td>
                    <a
                      href={`/explore/runs/${run.id}`}
                      className="hover:underline"
                      onClick={linkClick((url) => void navigate(url), `/explore/runs/${run.id}`)}
                    >
                      <span className="block text-text">{sourceInfo(run.client).title}</span>
                      <span className="block font-mono text-micro text-muted">
                        {[run.resource, run.method].filter(Boolean).join(".")}
                      </span>
                    </a>
                  </Td>
                  <Td className="max-w-72 truncate font-mono text-label text-muted" title={formatArgsSummary(run.args, 12)}>
                    {formatArgsSummary(run.args)}
                  </Td>
                  <Td className="text-right tabular-nums">{formatNumber(run.item_count)}</Td>
                  <Td className="text-label text-muted">
                    {run.cache.mode} · {run.cache.hits} hit{run.cache.hits === 1 ? "" : "s"}
                  </Td>
                  <Td className={run.status === "error" ? "text-conflict" : "text-agree"}>{run.status}</Td>
                  <Td onClick={(event) => event.stopPropagation()}>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Delete run ${run.id}`}
                      onClick={() => setPending(run)}
                    >
                      <Trash2 size={14} aria-hidden />
                    </Button>
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
      )}
      {runs.hasNextPage && (
        <Button onClick={() => void runs.fetchNextPage()} disabled={runs.isFetchingNextPage}>
          {runs.isFetchingNextPage ? "Loading…" : "Show more"}
        </Button>
      )}
      <ConfirmDialog
        open={pending !== null}
        onCancel={() => setPending(null)}
        onConfirm={() => {
          if (pending !== null) remove.mutate(pending.id);
          setPending(null);
        }}
        title="Delete this run?"
        confirmLabel="Delete run"
        detail={`Run ${pending?.id ?? ""} (${pending !== null ? callName(pending) : ""}) and its stored result will be removed. The cached entities stay.`}
      />
      {remove.isError && <p role="alert" className="text-micro text-conflict">{errorMessage(remove.error)}</p>}
    </div>
  );
}

function CanonRunsTable() {
  const navigate = useNavigate();
  const runs = useCanonRuns();
  const remove = useDeleteCanonRun();
  const [pending, setPending] = useState<CanonRunSummary | null>(null);
  const [query, setQuery] = useState("");

  if (runs.isError) return <ErrorState problem="Canon runs could not be loaded" error={runs.error} onRetry={() => void runs.refetch()} />;
  if (runs.isPending) return <SkeletonRows rows={6} />;

  const needle = query.trim().toLowerCase();
  const rows = runs.data.pages.flat().filter((run) =>
    matchesNeedle(needle, [run.label, run.mode, run.status]),
  );
  if (runs.data.pages.flat().length === 0) {
    return (
      <EmptyState
        message="No canon runs yet. Resolve an identifier on the Canon page and it will appear here."
        action={{ label: "Open Canon", onClick: () => void navigate("/canon") }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <Input
        type="search"
        value={query}
        placeholder="Filter by label, mode, or status"
        aria-label="Filter canon runs"
        className="max-w-sm"
        onChange={(event) => setQuery(event.target.value)}
      />
      {rows.length === 0 ? (
        <EmptyState
          message={`No canon run matches “${query}”.`}
          action={{ label: "Reset filter", onClick: () => setQuery("") }}
        />
      ) : (
        <TableWrap label="Canon runs">
          <Table>
            <Thead>
              <tr>
                <Th scope="col" className="w-28">When</Th>
                <Th scope="col">Mode</Th>
                <Th scope="col">Label</Th>
                <Th scope="col" className="text-right">Entities</Th>
                <Th scope="col" className="text-right">Conflicts</Th>
                <Th scope="col">Status</Th>
                <Th scope="col" className="w-10"><span className="sr-only">Delete</span></Th>
              </tr>
            </Thead>
            <tbody>
              {rows.map((run) => (
                <Tr key={run.id} onClick={() => void navigate(`/canon/runs/${run.id}`)}>
                  <Td><RelativeTime date={run.started_at} /></Td>
                  <Td>{run.mode}</Td>
                  <Td>
                    <a
                      href={`/canon/runs/${run.id}`}
                      className="text-accent-text hover:underline"
                      onClick={linkClick((url) => void navigate(url), `/canon/runs/${run.id}`)}
                      title={run.label}
                    >
                      <span className="line-clamp-1 max-w-96">{run.label}</span>
                    </a>
                  </Td>
                  <Td className="text-right tabular-nums">{formatNumber(run.entity_count)}</Td>
                  <Td className={`text-right tabular-nums ${run.conflict_count > 0 ? "text-conflict" : "text-muted"}`}>
                    {formatNumber(run.conflict_count)}
                  </Td>
                  <Td className={run.status === "error" ? "text-conflict" : run.status === "running" ? "text-minor" : "text-agree"}>
                    {run.status}
                  </Td>
                  <Td onClick={(event) => event.stopPropagation()}>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Delete canon run ${run.id}`}
                      onClick={() => setPending(run)}
                    >
                      <Trash2 size={14} aria-hidden />
                    </Button>
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
      )}
      {runs.hasNextPage && (
        <Button onClick={() => void runs.fetchNextPage()} disabled={runs.isFetchingNextPage}>
          {runs.isFetchingNextPage ? "Loading…" : "Show more"}
        </Button>
      )}
      <ConfirmDialog
        open={pending !== null}
        onCancel={() => setPending(null)}
        onConfirm={() => {
          if (pending !== null) remove.mutate(pending.id);
          setPending(null);
        }}
        title="Delete this canon run?"
        confirmLabel="Delete run"
        detail={`The ${pending?.mode ?? ""} run for "${pending?.label ?? ""}" and its stored resolutions will be removed. Stored source answers stay in the canon store.`}
      />
      {remove.isError && <p role="alert" className="text-micro text-conflict">{errorMessage(remove.error)}</p>}
    </div>
  );
}

/** Case-insensitive needle match over the row's searchable texts. */
function matchesNeedle(needle: string, texts: string[]): boolean {
  if (needle === "") return true;
  return texts.some((text) => text.toLowerCase().includes(needle));
}

function callName(run: RunSummary): string {
  return [run.client, run.resource, run.method].filter(Boolean).join(".");
}
