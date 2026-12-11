import type { EntityView } from "../../../api/types";
import { OrganizationOverview } from "./OrganizationOverview";
import { PersonOverview } from "./PersonOverview";
import { ProjectOverview } from "./ProjectOverview";
import { VenueOverview } from "./VenueOverview";
import { WorkOverview } from "./WorkOverview";
import { fieldsByName } from "./parts";

interface OverviewTabProps {
  view: EntityView;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
}

/** The entity's facts in dedicated sections, laid out per kind; the first tab of the entity page. */
export function OverviewTab({ view, onOpenRecord }: OverviewTabProps) {
  const fields = fieldsByName(view);
  switch (view.kind) {
    case "work":
      return <WorkOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
    case "person":
      return <PersonOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
    case "organization":
      return <OrganizationOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
    case "venue":
      return <VenueOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
    case "project":
      return <ProjectOverview view={view} fields={fields} onOpenRecord={onOpenRecord} />;
    default:
      return (
        <p className="text-label text-muted">This kind of entity has no overview yet. The Fields tab lists its values.</p>
      );
  }
}
