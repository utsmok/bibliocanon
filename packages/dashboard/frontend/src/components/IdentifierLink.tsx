import { ExternalLink } from "lucide-react";
import { Tooltip } from "./Tooltip";

/**
 * Resolver URL per scheme, from the SPEC's canon section. A value that is
 * already a URL (raid, url) links to itself; unknown schemes do not link.
 */
const RESOLVERS: Record<string, (value: string) => string> = {
  doi: (v) => `https://doi.org/${v}`,
  orcid: (v) => `https://orcid.org/${v}`,
  ror: (v) => `https://ror.org/${v}`,
  issn: (v) => `https://portal.issn.org/resource/ISSN/${v}`,
  issnl: (v) => `https://portal.issn.org/resource/ISSN/${v}`,
  wikidata: (v) => `https://www.wikidata.org/wiki/${v}`,
  openalex: (v) => `https://openalex.org/${v}`,
  pmid: (v) => `https://pubmed.ncbi.nlm.nih.gov/${v}`,
  pmcid: (v) => `https://www.ncbi.nlm.nih.gov/pmc/articles/${v}`,
  arxiv: (v) => `https://arxiv.org/abs/${v}`,
  isbn: (v) => `https://worldcat.org/isbn/${v}`,
  omid: (v) => `https://opencitations.net/meta/${v}`,
  s2: (v) => `https://www.semanticscholar.org/paper/${v}`,
  scopus: (v) => `https://www.scopus.com/authid/detail.uri?authorId=${v}`,
  dblp: (v) => `https://dblp.org/pid/${v}`,
  grid: (v) => `https://www.grid.ac/institutes/${v}`,
  doaj: (v) => `https://doaj.org/toc/${v}`,
  re3data: (v) => `https://www.re3data.org/repository/${v}`,
  gtr: (v) => `https://gtr.ukri.org/projects?ref=${v}`,
  handle: (v) => `https://hdl.handle.net/${v}`,
  isni: (v) => `https://isni.org/isni/${v}`,
  viaf: (v) => `https://viaf.org/viaf/${v}`,
  gnd: (v) => `https://d-nb.info/gnd/${v}`,
  raid: (v) => v,
  url: (v) => v,
};

interface IdentifierLinkProps {
  /** Scheme such as `doi`; shown before the value. */
  scheme: string;
  /** The identifier's value, without the scheme prefix. */
  value: string;
}

/** A monospace identifier linked to its authority page when a resolver exists. */
export function IdentifierLink({ scheme, value }: IdentifierLinkProps) {
  const resolve = RESOLVERS[scheme];
  return (
    <span className="inline-flex min-w-0 max-w-full items-center gap-1 font-mono text-label">
      <span className="text-muted">{scheme}:</span>
      {resolve !== undefined ? (
        <a
          href={resolve(value)}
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
