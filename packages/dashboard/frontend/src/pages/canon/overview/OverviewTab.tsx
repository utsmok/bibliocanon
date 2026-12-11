import { CircleAlert, TriangleAlert } from "lucide-react";
import type { EntityView } from "../../../api/types";
import { cardinalitySentence } from "../../../lib/curation";
import { Button } from "../../../components/Button";
import { EmptyState } from "../../../components/EmptyState";
import { OrganizationOverview } from "./OrganizationOverview";
import { PersonOverview } from "./PersonOverview";
import { ProjectOverview } from "./ProjectOverview";
import { VenueOverview } from "./VenueOverview";
import { WorkOverview } from "./WorkOverview";
import { fieldsByName } from "./parts";

interface OverviewTabProps {
  view: EntityView;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
  /** Opens the Fields tab with the conflicts filter (from the banner). */
  onReviewConflicts?: () => void;
}

/** The entity's facts in dedicated sections, laid out per kind; the first tab of the entity page. */
export function OverviewTab({ view, onOpenRecord, onReviewConflicts }: OverviewTabProps) {
  const fields = fieldsByName(view);
  const conflicts = view.fields.filter((field) => field.conflict === "conflict").length;

  let body: React.ReactNode;
  switch (view.kind) {
    case "work":
      body = <WorkOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
      break;
    case "person":
      body = <PersonOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
      break;
    case "organization":
      body = <OrganizationOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
      break;
    case "venue":
      body = <VenueOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
      break;
    case "project":
      body = <ProjectOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
      break;
    default:
      body = <p className="text-label text-muted">This kind of entity has no overview yet. The Fields tab lists its values.</p>;
  }

  const empty =
    body === null ||
    (view.fields.length === 0 && Object.keys(view.entity).length === 0 && Object.keys(view.metrics).length === 0);

  return (
    <div className="flex flex-col gap-6">
      {conflicts > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-[var(--radius-base)] border border-border bg-surface px-3 py-2">
          <TriangleAlert size={15} aria-hidden className="shrink-0 text-conflict" />
          <p className="text-label font-medium">
            {conflicts === 1 ? "1 field has" : `${conflicts} fields have`} different values across sources.
          </p>
          {onReviewConflicts !== undefined && (
            <Button variant="secondary" size="sm" onClick={onReviewConflicts}>
              Review conflicts
            </Button>
          )}
        </div>
      )}
      {(view.warnings?.length ?? 0) > 0 && (
        <ul className="flex flex-col gap-1 rounded-[var(--radius-base)] border border-border px-3 py-2">
          {view.warnings!.map((warning, position) => (
            <li key={position} className="flex items-start gap-2 text-label">
              <CircleAlert size={14} aria-hidden className="mt-0.5 shrink-0 text-minor" />
              <span>{cardinalitySentence(warning, view.kind)}</span>
            </li>
          ))}
        </ul>
      )}
      {empty ? <EmptyState message="This entity has no overview facts stored. The Fields and Sources tabs show what was recorded." /> : body}
    </div>
  );
}
