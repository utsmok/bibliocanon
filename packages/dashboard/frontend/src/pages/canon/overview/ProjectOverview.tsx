import type { EntityView, FieldView } from "../../../api/types";
import { IdentifierLink } from "../../../components/IdentifierLink";
import { formatDate } from "../../../lib/format";
import {
  amountText,
  asArray,
  asString,
  dateText,
  metricSources,
  orgRef,
  personRef,
  topicGroups,
  topics,
  type OrgRefView,
  type PersonRefView,
} from "../../../lib/canonview";
import {
  CompareBySource,
  FactList,
  Keywords,
  LinkList,
  OrgRefInline,
  PersonRefInline,
  Section,
  SourceTable,
  TopicGroups,
  type Fact,
  type MetricColumn,
} from "./parts";

const METRIC_COLUMNS: MetricColumn[] = [
  { label: "Works", get: (m) => (m.worksCount === null ? "" : m.worksCount) },
];

/** Overview sections of a project: funding, people, organizations, topics, keywords, metrics. */
export function ProjectOverview({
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
  const investigators = asArray(entity.investigators).map(personRef).filter((p): p is PersonRefView => p !== null);
  const participants = asArray(entity.participants).map(orgRef).filter((o): o is OrgRefView => o !== null);

  const facts: Fact[] = [];
  const code = asString(entity.code);
  if (code !== null) facts.push({ label: "Award code", value: <span className="font-mono">{code}</span> });
  const programme = asString(entity.programme);
  if (programme !== null) facts.push({ label: "Programme", value: programme });
  const funder = orgRef(entity.funder);
  if (funder !== null) facts.push({ label: "Funder", value: <OrgRefInline org={funder} /> });
  const startText = dateText(entity.start);
  const endText = dateText(entity.end);
  const startLabel = startText === null ? null : formatDate(startText);
  const endLabel = endText === null ? null : formatDate(endText);
  if (startLabel !== null && endLabel !== null) facts.push({ label: "Dates", value: `${startLabel} to ${endLabel}` });
  else if (startLabel !== null) facts.push({ label: "Start", value: startLabel });
  else if (endLabel !== null) facts.push({ label: "End", value: endLabel });
  const amount = amountText(entity.amount);
  if (amount !== null) facts.push({ label: "Amount", value: amount });
  const amountUsd = amountText(entity.amount_usd);
  if (amountUsd !== null && amountUsd !== amount) facts.push({ label: "Amount (USD)", value: amountUsd });
  const projectUrl = asString(entity.url);
  const abstract = asString(entity.abstract);
  const identifiers = view.identifiers.filter((entry) => asString(entry.scheme) !== null);

  return (
    <div className="flex flex-col gap-8">
      {projectUrl !== null && (
        <Section title="Links">
          <LinkList urls={[projectUrl]} field={fields.get("url")} />
        </Section>
      )}

      {facts.length > 0 && (
        <Section title="Project">
          <FactList facts={facts} />
          {identifiers.length > 0 && (
            <FactList
              facts={[
                {
                  label: "Identifiers",
                  value: (
                    <span className="flex flex-wrap gap-2">
                      {identifiers.map((entry, index) => (
                        <IdentifierLink
                          key={`${entry.scheme}:${entry.value}:${index}`}
                          scheme={entry.scheme ?? ""}
                          value={entry.value ?? ""}
                        />
                      ))}
                    </span>
                  ),
                },
              ]}
            />
          )}
        </Section>
      )}

      {investigators.length > 0 && (
        <Section title="Investigators">
          <ul className="flex flex-col gap-1 text-label">
            {investigators.map((person, index) => (
              <li key={`${person.name ?? person.orcid ?? index}`}>
                <PersonRefInline person={person} />
              </li>
            ))}
          </ul>
        </Section>
      )}

      {participants.length > 0 && (
        <Section title="Participants">
          <ul className="flex flex-col gap-1 text-label">
            {participants.map((org, index) => (
              <li key={`${org.ror ?? org.name ?? index}`}>
                <OrgRefInline org={org} />
              </li>
            ))}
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

      {abstract !== null && (
        <Section title="Abstract">
          <p className="max-w-prose whitespace-pre-wrap text-body">{abstract}</p>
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

