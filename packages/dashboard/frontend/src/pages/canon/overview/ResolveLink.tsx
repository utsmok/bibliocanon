import type { ReactNode } from "react";
import { useNavigate } from "react-router";
import { ExternalLink } from "lucide-react";
import { useCanonResolve } from "../../../api/hooks";
import { errorMessage } from "../../../api/client";
import { externalUrl, resolveKindFor } from "../links";

interface ResolveLinkProps {
  /** Identifier scheme such as `doi` or `orcid`. */
  scheme: string;
  /** Identifier value without the scheme prefix. */
  value: string;
  /** The visible name or id; the primary click resolves it in Canon. */
  children: ReactNode;
  className?: string;
}

/**
 * Primary click on an identifier resolves it in Canon (POST /resolve,
 * navigate with the job id in state); a small icon beside it opens the
 * authority page outside. Schemes that Canon cannot resolve keep their
 * external link, and unknown schemes stay plain text.
 */
export function ResolveLink({ scheme, value, children, className = "" }: ResolveLinkProps) {
  const kind = resolveKindFor(scheme, value);
  const resolve = useCanonResolve();
  const navigate = useNavigate();
  const url = externalUrl(scheme, value);
  const safeUrl = url !== null && /^https?:\/\//i.test(url) ? url : null;

  if (kind === null) {
    if (safeUrl === null) return <span className={className}>{children}</span>;
    return (
      <a href={safeUrl} target="_blank" rel="noreferrer" className={`inline-flex items-center gap-1 text-accent-text hover:underline ${className}`}>
        {children}
        <ExternalLink size={11} className="text-muted" aria-hidden />
        <span className="sr-only">{` (opens the ${scheme} record)`}</span>
      </a>
    );
  }

  return (
    <span className={`inline-flex min-w-0 flex-wrap items-center gap-x-1 ${className}`}>
      <button
        type="button"
        aria-busy={resolve.isPending}
        onClick={() => {
          if (resolve.isPending) return;
          resolve.mutate(
            { kind, ids: [value], refresh: false },
            {
              onSuccess: (started) => {
                void navigate(`/canon/runs/${started.canon_run_id}`, { state: { jobId: started.job_id } });
              },
            },
          );
        }}
        className="min-w-0 cursor-pointer break-all text-left hover:text-accent-text hover:underline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
      >
        {children}
      </button>
      {safeUrl !== null && (
        <a href={safeUrl} target="_blank" rel="noreferrer" className="text-muted hover:text-text" aria-label={`Open the ${scheme} record outside`}>
          <ExternalLink size={11} aria-hidden />
        </a>
      )}
      {resolve.isError && (
        <span role="alert" className="text-micro text-conflict">
          {errorMessage(resolve.error)}
        </span>
      )}
    </span>
  );
}
