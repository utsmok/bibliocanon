import { ExternalLink } from "lucide-react";
import { Tooltip } from "./Tooltip";
import { safeUrl } from "../lib/safeUrl";

/**
 * Resolver URL per scheme, from the SPEC's canon section. Path segments and
 * query values are percent-encoded, so `?`, `#`, and whitespace in a value
 * cannot break the URL or inject new parameters.
 */
const RESOLVERS: Record<string, (value: string) => string> = {
  doi: (v) => `https://doi.org/${encodePath(v)}`,
  orcid: (v) => `https://orcid.org/${encodePath(v)}`,
  ror: (v) => `https://ror.org/${encodePath(v)}`,
  issn: (v) => `https://portal.issn.org/resource/ISSN/${encodePath(v)}`,
  issnl: (v) => `https://portal.issn.org/resource/ISSN/${encodePath(v)}`,
  wikidata: (v) => `https://www.wikidata.org/wiki/${encodePath(v)}`,
  openalex: (v) => `https://openalex.org/${encodePath(v)}`,
  pmid: (v) => `https://pubmed.ncbi.nlm.nih.gov/${encodePath(v)}`,
  pmcid: (v) => `https://www.ncbi.nlm.nih.gov/pmc/articles/${encodePath(v)}`,
  arxiv: (v) => `https://arxiv.org/abs/${encodePath(v)}`,
  isbn: (v) => `https://worldcat.org/isbn/${encodePath(v)}`,
  omid: (v) => `https://opencitations.net/meta/${encodePath(v)}`,
  s2: (v) => `https://www.semanticscholar.org/paper/${encodePath(v)}`,
  scopus: (v) => `https://www.scopus.com/authid/detail.uri?authorId=${encodeURIComponent(v)}`,
  dblp: (v) => `https://dblp.org/pid/${encodePath(v)}`,
  grid: (v) => `https://www.grid.ac/institutes/${encodePath(v)}`,
  doaj: (v) => `https://doaj.org/toc/${encodePath(v)}`,
  re3data: (v) => `https://www.re3data.org/repository/${encodePath(v)}`,
  gtr: (v) => `https://gtr.ukri.org/projects?ref=${encodeURIComponent(v)}`,
  handle: (v) => `https://hdl.handle.net/${encodePath(v)}`,
  isni: (v) => `https://isni.org/isni/${encodePath(v)}`,
  viaf: (v) => `https://viaf.org/viaf/${encodePath(v)}`,
  gnd: (v) => `https://d-nb.info/gnd/${encodePath(v)}`,
  raid: (v) => v,
  url: (v) => v,
};

/** Encode each path segment, keeping the `/` separators readable. */
function encodePath(value: string): string {
  return value.split("/").map(encodeURIComponent).join("/");
}

interface IdentifierLinkProps {
  /** Scheme such as `doi`; shown before the value. */
  scheme: string;
  /** The identifier's value, without the scheme prefix. */
  value: string;
}

/** A monospace identifier linked to its authority page when a resolver exists. */
export function IdentifierLink({ scheme, value }: IdentifierLinkProps) {
  const resolve = RESOLVERS[scheme];
  // Every href, including passthrough raid/url values from upstream
  // metadata, must be http(s); anything else renders as plain text.
  const href = resolve === undefined ? null : safeUrl(resolve(value));
  return (
    <span className="inline-flex min-w-0 max-w-full items-center gap-1 font-mono text-label">
      <span className="text-muted">{scheme}:</span>
      {href !== null ? (
        <a
          href={href}
          target="_blank"
          rel="noreferrer"
          className="break-all text-accent-text hover:underline"
        >
          {value}
          <ExternalLink size={11} className="ml-0.5 inline align-[-1px]" aria-hidden />
          <span className="sr-only">{` (opens the ${scheme} record)`}</span>
        </a>
      ) : (
        <span className="break-all">{value}</span>
      )}
    </span>
  );
}

/** An identifier of the form `scheme:value`; tooltip shows the split. */
export function PidLink({ pid }: { pid: string }) {
  const colon = pid.indexOf(":");
  const scheme = colon === -1 ? "" : pid.slice(0, colon);
  const value = colon === -1 ? pid : pid.slice(colon + 1);
  return (
    <Tooltip content={`${scheme}:${value}`}>
      <span>
        <IdentifierLink scheme={scheme} value={value} />
      </span>
    </Tooltip>
  );
}
