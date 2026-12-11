import type { EntityView, FieldView } from "../../../api/types";
import { Disclosure } from "../../../components/Disclosure";
import { IdentifierLink, PidLink } from "../../../components/IdentifierLink";
import { TableWrap, Table, Thead, Th, Tr, Td } from "../../../components/DataTable";
import { formatDate, humanize } from "../../../lib/format";
import {
  affiliations,
  asArray,
  asString,
  metricSources,
  sourceMetrics,
  topicGroups,
  topics,
  workRefs,
} from "../../../lib/canonview";
import { sourceInfo } from "../../../lib/sources";
import {
  CompareBySource,
  FactList,
  FirstN,
  Keywords,
  LinkList,
  NameList,
  OrgRefInline,
  Section,
  SourceTable,
  sourceNames,
  TopicGroups,
  type Fact,
  type MetricColumn,
} from "./parts";

const METRIC_COLUMNS: MetricColumn[] = [
  { label: "Works", get: (m) => (m.worksCount === null ? "" : m.worksCount) },
  { label: "Citations", get: (m) => (m.citedByCount === null ? "" : m.citedByCount) },
  { label: "h index", get: (m) => (m.hIndex === null ? "" : m.hIndex) },
  { label: "i10 index", get: (m) => (m.i10Index === null ? "" : m.i10Index) },
];

const TIE_LIMIT = 10;

/** Overview sections of a person: names, identifiers, affiliations, topics, keywords, metrics. */
export function PersonOverview({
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
  const ties = affiliations(entity.affiliations);
  const orderedTies = [...ties].sort((left, right) => (left.org.ror === null ? 1 : 0) - (right.org.ror === null ? 1 : 0));
  const tieRows = orderedTies.map((tie, index) => (
    <Tr key={`${tie.org.ror ?? tie.org.name ?? ""}:${index}`}>
      <Td><OrgRefInline org={tie.org} /></Td>
      <Td>{tie.role ?? ""}</Td>
      <Td>{tie.relation === null ? "" : humanize(tie.relation)}</Td>
      <Td>{tie.start === null ? "" : formatDate(tie.start)}</Td>
      <Td>{tie.end === null ? "" : formatDate(tie.end)}</Td>
      <Td className="text-micro text-muted">{sourceNames(tie.sources)}</Td>
    </Tr>
  ));
  const personUrls = asArray(entity.urls).filter((u): u is string => typeof u === "string");
  const workCounts = metricSources(view.metrics, order)
    .map((source) => {
      const metrics = sourceMetrics(view.metrics, source);
      return metrics === null || metrics.worksCount === null ? null : `${sourceInfo(source).title} ${metrics.worksCount}`;
    })
    .filter((entry): entry is string => entry !== null);
  const topicList = topics(entity.topics);
  const words = asArray(entity.keywords).filter((w): w is string => typeof w === "string");
  const works = workRefs(entity.works);
  const observed = asArray(entity.observed_orcids).filter((o): o is string => typeof o === "string");

  const nameFacts: Fact[] = [];
  const given = asString(entity.given);
  const family = asString(entity.family);
  if (given !== null || family !== null)
    nameFacts.push({ label: "Full name", value: [given, family].filter((part) => part !== null).join(" ") });
  const others = asArray(entity.other_names).filter((n): n is string => typeof n === "string");
  if (others.length > 0) nameFacts.push({ label: "Name variants", value: <NameList names={others} /> });
  const country = asString(entity.country);
  if (country !== null) nameFacts.push({ label: "Country", value: country });
  if (workCounts.length > 0) nameFacts.push({ label: "Works", value: workCounts.join(", ") });

  return (
    <div className="flex flex-col gap-8">
      {(nameFacts.length > 0 || observed.length > 0) && (
        <Section title="Person">
          {nameFacts.length > 0 && <FactList facts={nameFacts} />}
          {observed.length > 0 && (
            <FactList
              facts={[
                {
                  label: "Other ORCID iDs",
                  value: (
                    <span className="flex flex-wrap gap-2">
                      {observed.map((orcid) => (
                        <IdentifierLink key={orcid} scheme="orcid" value={orcid} />
                      ))}
                    </span>
                  ),
                },
              ]}
            />
          )}
        </Section>
      )}

      {personUrls.length > 0 && (
        <Section title="Links">
          <LinkList urls={personUrls} field={fields.get("urls")} />
        </Section>
      )}

      {orderedTies.length > 0 && (
        <Section title="Affiliations">
          <TableWrap label="Affiliations of this person">
            <Table dense>
              <Thead>
                <Tr>
                  <Th scope="col">Organization</Th>
                  <Th scope="col">Role</Th>
                  <Th scope="col">Relation</Th>
                  <Th scope="col">From</Th>
                  <Th scope="col">To</Th>
                  <Th scope="col">Sources</Th>
                </Tr>
              </Thead>
              <tbody>{tieRows.slice(0, TIE_LIMIT)}</tbody>
            </Table>
          </TableWrap>
          {tieRows.length > TIE_LIMIT && (
            <Disclosure summary={`Show all ${tieRows.length} affiliations`}>
              <TableWrap label="More affiliations of this person">
                <Table dense>
                  <Thead>
                    <Tr>
                      <Th scope="col">Organization</Th>
                      <Th scope="col">Role</Th>
                      <Th scope="col">Relation</Th>
                      <Th scope="col">From</Th>
                      <Th scope="col">To</Th>
                      <Th scope="col">Sources</Th>
                    </Tr>
                  </Thead>
                  <tbody>{tieRows.slice(TIE_LIMIT)}</tbody>
                </Table>
              </TableWrap>
            </Disclosure>
          )}
        </Section>
      )}

      {works.length > 0 && (
        <Section title="Works">
          <FirstN
            items={works.map((ref, index) => (
              <li key={`${ref.doi ?? ref.title ?? index}`} className="flex flex-col gap-0.5 text-label">
                <span className="flex flex-wrap items-baseline gap-x-2">
                  {ref.year !== null && <span className="tabular-nums text-muted">{ref.year}</span>}
                  {ref.doi !== null ? (
                    <a
                      href={`https://doi.org/${ref.doi}`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-accent-text hover:underline"
                    >
                      {ref.title ?? ref.doi}
                    </a>
                  ) : (
                    <span>{ref.title ?? "Untitled"}</span>
                  )}
                </span>
                <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-micro text-muted">
                  {ref.venue !== null && <span>{ref.venue}</span>}
                  {ref.doi !== null && <IdentifierLink scheme="doi" value={ref.doi} />}
                  {ref.ids.map((entry) => (
                    <PidLink key={`${entry.scheme}:${entry.value}`} pid={`${entry.scheme}:${entry.value}`} />
                  ))}
                  {ref.sources.length > 0 && (
                    <span>{ref.sources.map((source) => sourceInfo(source).title).join(", ")}</span>
                  )}
                </span>
              </li>
            ))}
            wrap={(children) => <ol className="flex flex-col gap-1.5">{children}</ol>}
          />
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
