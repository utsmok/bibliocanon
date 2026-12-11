import type { EntityView, FieldView } from "../../../api/types";
import { humanize, formatNumber } from "../../../lib/format";
import { formatAmount, yearRange } from "../links";
import { ResolveLink } from "./ResolveLink";
import {
  asArray,
  asBool,
  asNumber,
  asString,
  licenses,
  metricSources,
  orgRef,
  topicGroups,
  topics,
} from "../../../lib/canonview";
import {
  CompareBySource,
  FactList,
  Keywords,
  LicenseLine,
  LinkList,
  OrgRefInline,
  Section,
  SourceTable,
  TopicGroups,
  type Fact,
  type MetricColumn,
} from "./parts";

const METRIC_COLUMNS: MetricColumn[] = [
  { label: "Works", get: (m) => (m.worksCount === null ? "" : formatNumber(m.worksCount)) },
  { label: "Citations", get: (m) => (m.citedByCount === null ? "" : formatNumber(m.citedByCount)) },
  { label: "h index", get: (m) => (m.hIndex === null ? "" : formatNumber(m.hIndex)) },
  { label: "i10 index", get: (m) => (m.i10Index === null ? "" : formatNumber(m.i10Index)) },
];

/** Overview sections of a venue: publication, open access, licenses, topics, keywords, metrics. */
export function VenueOverview({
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
  const licenseList = licenses(entity.licenses);

  const pubFacts: Fact[] = [];
  const type = asString(entity.type);
  if (type !== null) pubFacts.push({ label: "Type", value: humanize(type) });
  const issnL = asString(entity.issn_l);
  if (issnL !== null)
    pubFacts.push({
      label: "ISSN-L",
      value: (
        <ResolveLink scheme="issnl" value={issnL}>
          <span className="font-mono text-label">{issnL}</span>
        </ResolveLink>
      ),
    });
  const issns = asArray(entity.issns).filter((i): i is string => typeof i === "string");
  if (issns.length > 0)
    pubFacts.push({
      label: "ISSNs",
      value: (
        <span className="flex flex-wrap gap-2">
          {issns.map((issn) => (
            <ResolveLink key={issn} scheme="issn" value={issn}>
              <span className="font-mono text-label">{issn}</span>
            </ResolveLink>
          ))}
        </span>
      ),
    });
  const publisherText = asString(entity.publisher);
  const publisherOrg = orgRef(entity.publisher_org);
  if (publisherOrg !== null || publisherText !== null)
    pubFacts.push({
      label: "Publisher",
      value: publisherOrg !== null ? <OrgRefInline org={publisherOrg} /> : publisherText,
    });
  const country = asString(entity.country);
  if (country !== null) pubFacts.push({ label: "Country", value: country });
  const homepage = asString(entity.homepage);
  const venueUrls = homepage === null ? [] : [homepage];
  const languages = asArray(entity.languages).filter((l): l is string => typeof l === "string");
  if (languages.length > 0) pubFacts.push({ label: "Languages", value: languages.join(", ") });
  const startYear = asNumber(entity.start_year);
  const endYear = asNumber(entity.end_year);
  const years = yearRange(startYear, endYear);
  if (years !== null) pubFacts.push({ label: "Years", value: years });
  const status = asString(entity.status);
  if (status !== null) pubFacts.push({ label: "ISSN status", value: humanize(status) });

  const oaFacts: Fact[] = [];
  const openAccess = asBool(entity.open_access);
  if (openAccess !== null) oaFacts.push({ label: "Open access", value: openAccess ? "Yes" : "No" });
  if (entity.in_doaj === true) oaFacts.push({ label: "In DOAJ", value: "Yes" });
  if (entity.seal === true) oaFacts.push({ label: "DOAJ Seal", value: "Yes" });
  const oaModel = asString(entity.oa_model);
  if (oaModel !== null) oaFacts.push({ label: "OA model", value: humanize(oaModel) });
  const oaStart = asNumber(entity.oa_start);
  if (oaStart !== null) pubFacts.push({ label: "Open since", value: String(oaStart) });
  const apc = formatAmount(entity.apc);
  if (apc !== null) oaFacts.push({ label: "APC", value: apc });
  const apcPrices = asArray(entity.apc_prices).map(formatAmount).filter((p): p is string => p !== null);
  if (apcPrices.length > 0) oaFacts.push({ label: "Listed prices", value: apcPrices.join(", ") });
  const preservation = asArray(entity.preservation).filter((p): p is string => typeof p === "string");
  if (preservation.length > 0) oaFacts.push({ label: "Preservation", value: preservation.join(", ") });
  const review = asArray(entity.review_process).filter((r): r is string => typeof r === "string");
  if (review.length > 0) oaFacts.push({ label: "Review process", value: review.map(humanize).join(", ") });

  const hasContent =
    pubFacts.length > 0 || venueUrls.length > 0 || oaFacts.length > 0 || licenseList.length > 0 ||
    topicList.length > 0 || words.length > 0 || metricSources(view.metrics, order).length > 0;

  return (
    <div className="flex flex-col gap-8">
      {!hasContent && (
        <p className="text-label text-muted">This venue has no overview facts stored. The Fields and Sources tabs show what was recorded.</p>
      )}
      {pubFacts.length > 0 && (
        <Section title="Publication">
          <FactList facts={pubFacts} />
        </Section>
      )}

      {venueUrls.length > 0 && (
        <Section title="Links">
          <LinkList urls={venueUrls} field={fields.get("homepage")} />
        </Section>
      )}

      {(oaFacts.length > 0 || licenseList.length > 0) && (
        <Section title="Open access">
          {oaFacts.length > 0 && <FactList facts={oaFacts} />}
          {licenseList.length > 0 && (
            <ul className="flex flex-col gap-1 text-label">
              {licenseList.map((license, index) => (
                <li key={`${license.raw}:${index}`}>
                  <LicenseLine license={license} />
                </li>
              ))}
            </ul>
          )}
          <CompareBySource field={fields.get("licenses")} view={view} order={order} onOpenRecord={onOpenRecord} />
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
