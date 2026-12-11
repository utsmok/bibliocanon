import { memo } from "react";
import { useNavigate } from "react-router";
import { Braces, Globe } from "lucide-react";
import type { RunItem } from "../../../api/types";
import { errorMessage } from "../../../api/client";
import { Button } from "../../../components/Button";
import { Disclosure } from "../../../components/Disclosure";
import { FieldList, FieldValue, isEmptyValue } from "../../../components/FieldValue";
import { IdentifierLink } from "../../../components/IdentifierLink";
import { RelativeTime } from "../../../components/RelativeTime";
import { useCanonResolve } from "../../../api/hooks";
import { classifyValue } from "../../../lib/format";

interface RecordCardProps {
  item: RunItem;
  /** Field name to description, from the model's JSON schema. */
  docs?: Record<string, string>;
  onShowJson: (item: RunItem) => void;
}

/** Top-level keys whose values count as identifiers. */
const IDENT_KEY = /^(.*_)?(ids?|doi|issn|orcid|ror|wikidata|openalex|pmid|pmcid|arxiv|isni|viaf|gnd)$/;
const TITLE_FIELDS = ["title", "display_name", "name", "label", "id"] as const;

/** Which canon kind an identifier resolves as. */
const RESOLVE_KINDS: Record<string, "work" | "person" | "organization" | "venue"> = {
  doi: "work",
  orcid: "person",
  ror: "organization",
  issn: "venue",
};

const KIND_PRIORITY = ["work", "person", "organization", "venue"] as const;

export interface ResolveTarget {
  kind: (typeof KIND_PRIORITY)[number];
  ids: string[];
}

/**
 * The canon request one record resolves as: the identifiers of the first
 * kind in priority order that the record carries. Identifiers of other
 * kinds are left out, so a work request never receives an ISSN.
 */
export function resolveTarget(identifiers: Identifier[]): ResolveTarget | null {
  for (const kind of KIND_PRIORITY) {
    const ids = identifiers
      .filter((id) => RESOLVE_KINDS[id.scheme] === kind)
      .map((id) => id.value);
    if (ids.length > 0) return { kind, ids };
  }
  return null;
}

/** URL prefixes a record value may carry, with the identifier they hold. */
const HOST_PREFIXES: { prefix: string; scheme: string; part: "keep" | "last" }[] = [
  { prefix: "doi.org/", scheme: "doi", part: "keep" },
  { prefix: "orcid.org/", scheme: "orcid", part: "last" },
  { prefix: "ror.org/", scheme: "ror", part: "last" },
  { prefix: "openalex.org/", scheme: "openalex", part: "last" },
  { prefix: "wikidata.org/wiki/", scheme: "wikidata", part: "last" },
  { prefix: "portal.issn.org/resource/ISSN/", scheme: "issn", part: "last" },
  { prefix: "pubmed.ncbi.nlm.nih.gov/", scheme: "pmid", part: "last" },
];

export interface Identifier {
  scheme: string;
  value: string;
}

/** Identifier-like top-level values of one record, as scheme plus bare value. */
export function extractIdentifiers(data: Record<string, unknown>): Identifier[] {
  const out: Identifier[] = [];
  for (const [key, value] of Object.entries(data)) {
    if (!IDENT_KEY.test(key)) continue;
    const values = Array.isArray(value) ? value : [value];
    for (const entry of values) {
      if (typeof entry !== "string" || entry === "") continue;
      const found = normalizeIdentifier(key, entry);
      if (found !== null) out.push(found);
    }
  }
  const seen = new Set<string>();
  return out.filter((id) => {
    const fingerprint = `${id.scheme}:${id.value}`;
    if (seen.has(fingerprint)) return false;
    seen.add(fingerprint);
    return true;
  });
}

function normalizeIdentifier(key: string, raw: string): Identifier | null {
  if (/^https?:\/\//i.test(raw)) {
    for (const { prefix, scheme, part } of HOST_PREFIXES) {
      const index = raw.indexOf(prefix);
      if (index === -1) continue;
      const tail = raw.slice(index + prefix.length).replace(/\/$/, "");
      const value =
        part === "keep" ? tail : (tail.split("/").filter(Boolean).at(-1) ?? tail);
      return value === "" ? null : { scheme, value };
    }
    return null;
  }
  const classified = classifyValue(raw);
  if (classified === "doi" || classified === "orcid" || classified === "ror" || classified === "issn") {
    return { scheme: classified, value: raw };
  }
  if (/^[WPSCGTAIF]\d{6,}$/.test(raw)) return { scheme: "openalex", value: raw };
  if (/^[QP]\d+$/.test(raw)) return { scheme: "wikidata", value: raw };
  if (/^[A-Z]{2}\d+$/.test(raw)) return { scheme: key.replace(/_ids?$/, ""), value: raw };
  return null;
}

/**
 * One record of a run's result: title, identifier chips, where the record
 * came from, and the remaining fields through the shared FieldList.
 */
export const RecordCard = memo(function RecordCard({ item, docs, onShowJson }: RecordCardProps) {
  const navigate = useNavigate();
  const resolve = useCanonResolve();

  const data: unknown = item.data;
  if (data === null || typeof data !== "object" || Array.isArray(data)) {
    return (
      <Card>
        <FieldValue value={data} compact />
      </Card>
    );
  }
  const record = data as Record<string, unknown>;
  const entries = Object.entries(record);
  const identifiers = extractIdentifiers(record);

  let title: { key: string; value: string } | null = null;
  for (const field of TITLE_FIELDS) {
    const value = record[field];
    if (typeof value === "string" && value !== "") {
      title = { key: field, value };
      break;
    }
  }

  const rest = entries.filter(([key]) => key !== title?.key && !IDENT_KEY.test(key));
  const filled = rest.filter(([, value]) => !isEmptyValue(value));
  const empty = rest.filter(([, value]) => isEmptyValue(value));
  const target = resolveTarget(identifiers);

  return (
    <Card>
      {title !== null && (
        <p className="break-words text-body font-medium text-text">
          <FieldValue value={title.value} name={title.key} compact />
        </p>
      )}
      {identifiers.length > 0 && (
        <ul className="flex flex-wrap gap-x-3 gap-y-0.5" aria-label="Identifiers">
          {identifiers.slice(0, 8).map((id) => (
            <li key={`${id.scheme}:${id.value}`}>
              <IdentifierLink scheme={id.scheme} value={id.value} />
            </li>
          ))}
          {identifiers.length > 8 && <li className="text-micro text-muted">+{identifiers.length - 8}</li>}
        </ul>
      )}
      <p className="flex flex-wrap items-center gap-1 text-micro text-muted">
        {item.from_cache ? "stored" : "fetched"} <RelativeTime date={item.fetched_at} />
        {item.http_id !== null && (
          <>
            <span aria-hidden>·</span>
            <a
              href={`/api/http/${item.http_id}`}
              target="_blank"
              rel="noreferrer"
              className="text-accent-text hover:underline"
            >
              response
            </a>
          </>
        )}
        {item.partial && (
          <span className="text-minor">Partial record: the source returned only selected fields.</span>
        )}
      </p>

      {filled.length > 0 && <FieldList data={Object.fromEntries(filled)} docs={docs} />}
      {empty.length > 0 && (
        <Disclosure summary={`Show ${empty.length} empty ${empty.length === 1 ? "field" : "fields"}`}>
          <FieldList data={Object.fromEntries(empty)} docs={docs} />
        </Disclosure>
      )}

      <div className="flex flex-wrap items-center gap-1.5">
        <Button variant="ghost" size="sm" onClick={() => onShowJson(item)}>
          <Braces size={13} aria-hidden />
          JSON
        </Button>
        {target !== null && (
          <Button
            variant="secondary"
            size="sm"
            onClick={() =>
              resolve.mutate(
                { kind: target.kind, ids: target.ids },
                {
                  onSuccess: (job) =>
                    void navigate(`/canon/runs/${job.canon_run_id}`, { state: { jobId: job.job_id } }),
                },
              )
            }
            disabled={resolve.isPending}
          >
            <Globe size={13} aria-hidden />
            Resolve in Canon
          </Button>
        )}
      </div>
      {resolve.isError && (
        <p role="alert" className="text-label text-conflict">
          The canon job could not be started: {errorMessage(resolve.error)}
        </p>
      )}
    </Card>
  );
});

function Card({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-[var(--radius-base)] border border-border bg-surface px-3 py-2.5">
      {children}
    </div>
  );
}
