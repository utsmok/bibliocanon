import type { EntityView, FieldView } from "../../../api/types";
import { formatNumber, humanize } from "../../../lib/format";
import { ResolveLink } from "./ResolveLink";
import {
  asArray,
  asNumber,
  asRecord,
  asString,
  metricSources,
  topicGroups,
  topics,
} from "../../../lib/canonview";
import { sourceInfo } from "../../../lib/sources";
import {
  CompareBySource,
  FactList,
  Keywords,
  LinkList,
  NameList,
  Section,
  SourceTable,
  TopicGroups,
  type Fact,
  type MetricColumn,
} from "./parts";

const METRIC_COLUMNS: MetricColumn[] = [
  { label: "Works", get: (m) => (m.worksCount === null ? "" : formatNumber(m.worksCount)) },
  { label: "Citations", get: (m) => (m.citedByCount === null ? "" : formatNumber(m.citedByCount)) },
  { label: "Grants", get: (m) => (m.grantsCount === null ? "" : formatNumber(m.grantsCount)) },
  { label: "h index", get: (m) => (m.hIndex === null ? "" : formatNumber(m.hIndex)) },
];

/** Overview sections of an organization: details, location, related identifiers, topics, keywords, metrics. */
export function OrganizationOverview({
  view,
  fields,
  onOpenRecord,
}: {
  view: EntityView;
  fields: Map<string, FieldView>;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
}) {
  const entity = view.entity;
  const order = view.sources.map((s) => s.source);
  const topicList = topics(entity.topics);
  const words = asArray(entity.keywords).filter((w): w is string => typeof w === "string");
  const domains = asArray(entity.domains).filter((d): d is string => typeof d === "string");

  const detailFacts: Fact[] = [];
  const types = asArray(entity.types).filter((t): t is string => typeof t === "string");
  if (types.length > 0) detailFacts.push({ label: "Types", value: types.map(humanize).join(", ") });
  const status = asString(entity.status);
  if (status !== null) detailFacts.push({ label: "Status", value: humanize(status) });
  const established = asNumber(entity.established);
  if (established !== null) detailFacts.push({ label: "Established", value: established });
  if (entity.funder === true) detailFacts.push({ label: "Funder", value: "Yes" });
  const orgUrls = asArray(entity.urls).filter((u): u is string => typeof u === "string");
  if (domains.length > 0) detailFacts.push({ label: "Domains", value: domains.join(", ") });
  const acronyms = asArray(entity.acronyms).filter((a): a is string => typeof a === "string");
  if (acronyms.length > 0) detailFacts.push({ label: "Acronyms", value: acronyms.join(", ") });
  const otherNames = asArray(entity.other_names).filter((n): n is string => typeof n === "string");
  if (otherNames.length > 0) detailFacts.push({ label: "Other names", value: <NameList names={otherNames} /> });

  const locationFacts: Fact[] = [];
  const city = asString(entity.city);
  const region = asString(entity.region);
  const country = asString(entity.country);
  if (city !== null || region !== null || country !== null) {
    locationFacts.push({
      label: "Place",
      value: [city, region, country].filter((part) => part !== null).join(", "),
    });
  }
  const latitude = asNumber(entity.latitude);
  const longitude = asNumber(entity.longitude);
  if (latitude !== null && longitude !== null)
    locationFacts.push({ label: "Coordinates", value: `${latitude}, ${longitude}` });

  return (
    <div className="flex flex-col gap-8">
      {detailFacts.length > 0 && (
        <Section title="Organization">
          <FactList facts={detailFacts} />
        </Section>
      )}

      {locationFacts.length > 0 && (
        <Section title="Location">
          <FactList facts={locationFacts} />
        </Section>
      )}

      {orgUrls.length > 0 && (
        <Section title="Links">
          <LinkList urls={orgUrls} field={fields.get("urls")} />
        </Section>
      )}

      {view.links.some((link) => asRecord(link)?.pid !== undefined && asRecord(link)?.pid !== null) && (
        <Section title="Related organizations">
          <ul className="flex flex-col gap-1 text-label">
            {view.links.map((link, index) => {
              const record = asRecord(link);
              if (record === null) return null;
              const pid = asRecord(record.pid);
              if (pid === null) return null;
              const scheme = asString(pid.scheme) ?? "";
              const value = asString(pid.value);
              if (value === null) return null;
              const relations = asArray(record.relations).filter((r): r is string => typeof r === "string");
              const sources = asArray(record.sources).filter((s): s is string => typeof s === "string");
              return (
                <li key={`${scheme}:${value}:${index}`} className="flex flex-wrap items-baseline gap-x-2">
                  {relations.length > 0 && (
                    <span className="text-muted">{relations.map((relation) => humanize(relation)).join(", ")}</span>
                  )}
                  <ResolveLink scheme={scheme} value={value}>
                    <span className="font-mono text-label">{`${scheme}:${value}`}</span>
                  </ResolveLink>
                  {sources.length > 0 && <span className="text-micro text-muted">{sources.map((s) => sourceInfo(s).title).join(", ")}</span>}
                </li>
              );
            })}
          </ul>
        </Section>
      )}

      {topicList.length > 0 && (
        <Section title="Topics">
          <TopicGroups groups={topicGroups(topicList)} />
          <CompareBySource field={fields.get("topics")} view={view} order={order} onOpenRecord={onOpenRecord} />
        </Section>
      )}

      {words.length > 0 && (
        <Section title="Keywords">
          <Keywords words={words} />
          <CompareBySource field={fields.get("keywords")} view={view} order={order} onOpenRecord={onOpenRecord} />
        </Section>
      )}

      {metricSources(view.metrics, order).length > 0 && (
        <Section title="Metrics">
          <SourceTable metrics={view.metrics} order={order} columns={METRIC_COLUMNS} />
        </Section>
      )}
    </div>
  );
}
