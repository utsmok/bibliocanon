import type { EntityView, FieldView } from "../../../api/types";
import type { PersonRefView } from "../../../lib/canonview";
import { IdentifierLink } from "../../../components/IdentifierLink";
import { Disclosure } from "../../../components/Disclosure";
import { TableWrap, Table, Thead, Th, Tr, Td } from "../../../components/DataTable";
import { formatDate, formatNumber, humanize } from "../../../lib/format";
import { safeHttpUrl } from "../links";
import { ResolveLink } from "./ResolveLink";
import {
  asArray,
  asBool,
  asRecord,
  asString,
  funding,
  institutions,
  licenseLabel,
  licenses,
  locations,
  mergedCountsByYear,
  metricSources,
  personRef,
  sortLocations,
  topicGroups,
  topics,
  workRefs,
  type PidView,
} from "../../../lib/canonview";
import {
  CompareBySource,
  CountsByYear,
  FactList,
  Keywords,
  LicenseLine,
  OrgRefInline,
  PersonRefInline,
  Section,
  SourceTable,
  sourceNames,
  TopicGroups,
  WorkRefList,
  type Fact,
  type MetricColumn,
} from "./parts";

const OA_COLUMNS: MetricColumn[] = [
  { label: "OA status", align: "left", get: (m) => (m.oaStatus === null ? "" : humanize(m.oaStatus)) },
  { label: "Access right", align: "left", get: (m) => (m.accessRight === null ? "" : humanize(m.accessRight)) },
];

const CITATION_COLUMNS: MetricColumn[] = [
  { label: "Citations", get: (m) => (m.citedByCount === null ? "" : formatNumber(m.citedByCount)) },
  { label: "References", get: (m) => (m.referencesCount === null ? "" : formatNumber(m.referencesCount)) },
  { label: "FWCI", get: (m) => (m.fwci === null ? "" : m.fwci.toFixed(2)) },
  { label: "Percentile", get: (m) => (m.citationPercentile === null ? "" : `${(m.citationPercentile * 100).toFixed(1)}%`) },
];

const LOCATIONS_LIMIT = 10;

/** Overview sections of a work: open access, locations, authors, institutions, topics, keywords, citations, funding, licenses, venue. */
export function WorkOverview({
  view,
  fields,
  onOpenRecord,
}: {
  view: EntityView;
  fields: Map<string, FieldView>;
  onOpenRecord: (source: string, recordId: string, kind: string) => void;
}) {
  const entity = view.entity;
  const isOa = asBool(entity.is_oa);
  const status = asString(entity.oa_status);
  const retracted = entity.retracted === true;
  const notice = asString(entity.retraction_notice);
  const places = sortLocations(locations(entity.locations));
  const authors = asArray(entity.authors).map(personRef).filter((p): p is NonNullable<typeof p> => p !== null);
  const orgs = institutions(entity.institutions);
  const rorOrgs = orgs.filter((entry) => entry.org.ror !== null);
  const plainOrgs = orgs.filter((entry) => entry.org.ror === null);
  const topicList = topics(entity.topics);
  const words = asArray(entity.keywords).filter((w): w is string => typeof w === "string");
  const citationMetrics = metricSources(view.metrics, []).length > 0;
  const refs = workRefs(entity.references);
  const cites = workRefs(entity.cited_by);
  const grants = funding(entity.funding);
  const licenseList = licenses(entity.licenses);
  const locationRows = places.map((place) => {
    const href = safeHttpUrl(place.url);
    return (
    <Tr key={place.url}>
      <Td>
        <span className="flex flex-col">
          {href !== null ? (
            <a href={href} target="_blank" rel="noreferrer" className="break-all text-accent-text hover:underline">
              {place.url}
            </a>
          ) : (
            <span className="break-all font-mono text-label">{place.url}</span>
          )}
          <span className="text-micro text-muted">{place.pdf ? "Full text" : "Landing page"}</span>
        </span>
      </Td>
      <Td>{place.kind === null ? "" : humanize(place.kind)}</Td>
      <Td>
        <span className="flex flex-col gap-0.5">
          {place.host !== null && <span>{place.host}</span>}
          {place.hostId !== null && (
            <IdentifierLink scheme={place.hostId.scheme} value={place.hostId.value} />
          )}
        </span>
      </Td>
      <Td>{place.hostOrg !== null ? <OrgRefInline org={place.hostOrg} /> : ""}</Td>
      <Td>{place.version === null ? "" : humanize(place.version)}</Td>
      <Td>{place.license === null ? "" : licenseLabel(place.license)}</Td>
      <Td>{place.isOa === null ? "" : place.isOa ? "Yes" : "No"}</Td>
      <Td>
        <span className="flex flex-col text-micro">
          {place.primary === true && <span className="font-medium text-accent-text">Primary</span>}
          {place.bestOa === true && <span className="whitespace-nowrap font-medium text-agree">Best OA</span>}
        </span>
      </Td>
      <Td className="text-micro text-muted">{sourceNames(place.sources)}</Td>
    </Tr>
    );
  });
  const venue = asRecord(entity.venue);
  const order = view.sources.map((s) => s.source);

  // Publication facts: what the work is and where it appeared.
  const pubFacts: Fact[] = [];
  const workType = asString(entity.type);
  if (workType !== null) pubFacts.push({ label: "Type", value: humanize(workType) });
  const pubDate = asString(entity.publication_date);
  if (pubDate !== null) pubFacts.push({ label: "Published", value: formatDate(pubDate) });
  const pubYear = entity.publication_year === undefined || entity.publication_year === null ? null : Number(entity.publication_year);
  if (pubDate === null && pubYear !== null && Number.isFinite(pubYear)) pubFacts.push({ label: "Published", value: String(pubYear) });
  const venueName = venue === null ? null : asString(venue.name);
  if (venueName !== null) pubFacts.push({ label: "Venue", value: venueName });
  const volume = asString(entity.volume);
  if (volume !== null) pubFacts.push({ label: "Volume", value: volume });
  const issue = asString(entity.issue);
  if (issue !== null) pubFacts.push({ label: "Issue", value: issue });
  const pages = asString(entity.pages);
  if (pages !== null) pubFacts.push({ label: "Pages", value: pages });
  const language = asString(entity.language);
  if (language !== null) pubFacts.push({ label: "Language", value: language });
  const abstract = asString(entity.abstract);

  const oaFacts: Fact[] = [];
  if (isOa !== null) oaFacts.push({ label: "Free to read", value: isOa ? "Yes" : "No" });
  if (status !== null) oaFacts.push({ label: "OA status", value: humanize(status) });
  if (retracted) oaFacts.push({ label: "Retracted", value: <span className="font-medium text-conflict">Yes</span> });
  if (notice !== null)
    oaFacts.push({
      label: "Retraction notice",
      value: <IdentifierLink scheme="doi" value={notice} />,
    });

  const hasContent =
    pubFacts.length > 0 || abstract !== null || oaFacts.length > 0 || citationMetrics || places.length > 0 ||
    authors.length > 0 || orgs.length > 0 || topicList.length > 0 || words.length > 0 ||
    refs.length > 0 || cites.length > 0 || grants.length > 0 || licenseList.length > 0 || venue !== null;

  return (
    <div className="flex flex-col gap-8">
      {pubFacts.length > 0 && (
        <Section title="Publication">
          <FactList facts={pubFacts} />
        </Section>
      )}

      {abstract !== null && (
        <Section title="Abstract">
          <p className="max-w-prose whitespace-pre-wrap text-body">{abstract}</p>
        </Section>
      )}

      {!hasContent && (
        <p className="text-label text-muted">This work has no overview facts stored. The Fields and Sources tabs show what was recorded.</p>
      )}

      {(oaFacts.length > 0 || citationMetrics) && (
        <Section title="Open access">
          {oaFacts.length > 0 && <FactList facts={oaFacts} />}
          <SourceTable metrics={view.metrics} order={order} columns={OA_COLUMNS} />
          <CompareBySource field={fields.get("oa_status")} view={view} order={order} onOpenRecord={onOpenRecord} />
        </Section>
      )}

      {places.length > 0 && (
        <Section title="Locations">
          <TableWrap label="Locations of this work">
            <Table dense>
              <Thead>
                <Tr>
                  <Th scope="col">Where</Th>
                  <Th scope="col">Type</Th>
                  <Th scope="col">Host</Th>
                  <Th scope="col">Host organization</Th>
                  <Th scope="col">Version</Th>
                  <Th scope="col">License</Th>
                  <Th scope="col">OA</Th>
                  <Th scope="col">Marks</Th>
                  <Th scope="col">Sources</Th>
                </Tr>
              </Thead>
              <tbody>{locationRows.slice(0, LOCATIONS_LIMIT)}</tbody>
            </Table>
          </TableWrap>
          {locationRows.length > LOCATIONS_LIMIT && (
            <Disclosure summary={`Show all ${locationRows.length} locations`}>
              <TableWrap label="More locations of this work">
                <Table dense>
                  <Thead>
                    <Tr>
                      <Th scope="col">Where</Th>
                      <Th scope="col">Type</Th>
                      <Th scope="col">Host</Th>
                      <Th scope="col">Host organization</Th>
                      <Th scope="col">Version</Th>
                      <Th scope="col">License</Th>
                      <Th scope="col">OA</Th>
                      <Th scope="col">Marks</Th>
                      <Th scope="col">Sources</Th>
                    </Tr>
                  </Thead>
                  <tbody>{locationRows.slice(LOCATIONS_LIMIT)}</tbody>
                </Table>
              </TableWrap>
            </Disclosure>
          )}
          <CompareBySource field={fields.get("locations")} view={view} order={order} onOpenRecord={onOpenRecord} />
        </Section>
      )}

      {authors.length > 0 && (
        <Section title="Authors">
          <AuthorList authors={authors} />
        </Section>
      )}

      {orgs.length > 0 && (rorOrgs.length > 0 || plainOrgs.length <= 3) && (
        <Section title="Institutions">
          <TableWrap label="Affiliated institutions">
            <Table dense>
              <Thead>
                <Tr>
                  <Th scope="col">Institution</Th>
                  <Th scope="col">Authors</Th>
                </Tr>
              </Thead>
              <tbody>
                {rorOrgs.map((entry, index) => (
                  <Tr key={`${entry.org.ror ?? entry.org.name ?? ""}:${index}`}>
                    <Td><OrgRefInline org={entry.org} /></Td>
                    <Td className="text-muted tabular-nums">
                      {entry.authors
                        .map((position) => authors[position]?.name ?? `#${position}`)
                        .join(", ")}
                    </Td>
                  </Tr>
                ))}
                {plainOrgs.length > 0 && plainOrgs.length <= 3 &&
                  plainOrgs.map((entry, index) => (
                    <Tr key={`${entry.org.name ?? ""}:${index}`}>
                      <Td>{entry.org.name}</Td>
                      <Td className="text-muted tabular-nums">
                        {entry.authors
                          .map((position) => authors[position]?.name ?? `#${position}`)
                          .join(", ")}
                      </Td>
                    </Tr>
                  ))}
              </tbody>
            </Table>
          </TableWrap>
          {plainOrgs.length > 3 && (
            <Disclosure summary={`${plainOrgs.length} affiliation strings without a ROR id`}>
              <ul className="flex flex-col gap-1 text-label">
                {plainOrgs.map((entry, index) => (
                  <li key={`${entry.org.name ?? ""}:${index}`} className="flex flex-wrap items-baseline gap-x-2">
                    <span>{entry.org.name}</span>
                    <span className="text-muted tabular-nums">
                      {entry.authors
                        .map((position) => authors[position]?.name ?? `#${position}`)
                        .join(", ")}
                    </span>
                  </li>
                ))}
              </ul>
            </Disclosure>
          )}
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

      {citationMetrics && (
        <Section title="Citations">
          <SourceTable metrics={view.metrics} order={order} columns={CITATION_COLUMNS} />
          <CountsByYear counts={mergedCountsByYear(view.metrics, order)} />
        </Section>
      )}

      {(refs.length > 0 || cites.length > 0) && (
        <Section title="References and cited by">
          {refs.length > 0 && (
            <Disclosure summary={`References (${refs.length})`}>
              <WorkRefList refs={refs} emptyText="No reference list" />
            </Disclosure>
          )}
          {cites.length > 0 && (
            <Disclosure summary={`Cited by (${cites.length})`}>
              <WorkRefList refs={cites} emptyText="No citation list" />
            </Disclosure>
          )}
        </Section>
      )}

      {grants.length > 0 && (
        <Section title="Funding">
          <ul className="flex flex-col gap-1">
            {grants.map((grant, index) => (
              <li key={`${grant.funderName ?? ""}:${grant.award ?? ""}:${index}`} className="flex flex-wrap items-baseline gap-x-2 text-label">
                {grant.funderName !== null && grant.funderIds.length > 0 ? (
                  <GrantFunderLink name={grant.funderName} ids={grant.funderIds} />
                ) : (
                  grant.funderName !== null && <span>{grant.funderName}</span>
                )}
                {grant.funderIds.map((entry) => (
                  <IdentifierLink key={`${entry.scheme}:${entry.value}`} scheme={entry.scheme} value={entry.value} />
                ))}
                {grant.award !== null && grant.award.includes("/") ? (
                  <ResolveLink scheme="award" value={grant.award.includes(":") ? grant.award : `award:${grant.award}`}>
                    <span className="font-mono text-muted">{grant.award}</span>
                  </ResolveLink>
                ) : (
                  grant.award !== null && <span className="font-mono text-muted">{grant.award}</span>
                )}
                {grant.sources.length > 0 && <span className="text-micro text-muted">{sourceNames(grant.sources)}</span>}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {licenseList.length > 0 && (
        <Section title="Licenses">
          <ul className="flex flex-col gap-1 text-label">
            {licenseList.map((license, index) => (
              <li key={`${license.raw}:${index}`}>
                <LicenseLine license={license} />
              </li>
            ))}
          </ul>
          <CompareBySource field={fields.get("licenses")} view={view} order={order} onOpenRecord={onOpenRecord} />
        </Section>
      )}

      {venue !== null && (
        <Section title="Venue">
          <FactList facts={venueFacts(venue)} />
        </Section>
      )}
    </div>
  );
}

function AffiliationList({ orgs }: { orgs: PersonRefView["affiliations"] }) {
  if (orgs.length === 0) return null;
  const sorted = [...orgs].sort((left, right) => (left.ror === null ? 1 : 0) - (right.ror === null ? 1 : 0));
  return (
    <span className="flex flex-col gap-0.5 text-muted">
      {sorted.map((org, index) => (
        <OrgRefInline key={index} org={org} />
      ))}
    </span>
  );
}

function AuthorList({ authors }: { authors: PersonRefView[] }) {
  const limit = 15;
  const shown = authors.slice(0, limit);
  const rest = authors.length - shown.length;
  const row = (author: PersonRefView, key: string, position: number) => (
    <li key={key} className="flex flex-wrap items-start gap-x-2 gap-y-0.5 text-label">
      <span className="tabular-nums text-muted">{position}.</span>
      <span className="flex min-w-0 flex-col gap-0.5">
        <PersonRefInline person={author} />
        <AffiliationList orgs={author.affiliations} />
      </span>
    </li>
  );
  return (
    <div className="flex flex-col gap-1.5">
      <ol className="flex flex-col gap-1.5">
        {shown.map((author, index) => row(author, `${author.name ?? author.orcid ?? index}`, index + 1))}
      </ol>
      {rest > 0 && (
        <Disclosure summary={`Show ${rest} more authors`}>
          <ol className="flex flex-col gap-1.5" start={limit + 1}>
            {authors.slice(limit).map((author, index) =>
              row(author, `${author.name ?? author.orcid ?? index}`, limit + index + 1),
            )}
          </ol>
        </Disclosure>
      )}
    </div>
  );
}

function venueFacts(venue: Record<string, unknown>): Fact[] {
  const facts: Fact[] = [];
  const name = asString(venue.name);
  if (name !== null) facts.push({ label: "Name", value: name });
  const issnL = asString(venue.issn_l);
  if (issnL !== null)
    facts.push({
      label: "ISSN-L",
      value: (
        <ResolveLink scheme="issnl" value={issnL}>
          <span className="font-mono text-label">{issnL}</span>
        </ResolveLink>
      ),
    });
  const issns = asArray(venue.issns).filter((i): i is string => typeof i === "string");
  if (issns.length > 0)
    facts.push({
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
  return facts;
}

/**
 * A grant's funder name resolves in Canon through its first resolvable id
 * (ROR preferred over a Crossref funder DOI); the id list stays external.
 */
function GrantFunderLink({ name, ids }: { name: string; ids: PidView[] }) {
  const ror = ids.find((entry) => entry.scheme === "ror");
  const funderDoi = ids.find((entry) => entry.scheme === "doi" && entry.value.startsWith("10.13039/"));
  const target = ror ?? funderDoi;
  if (target === undefined) return <span>{name}</span>;
  return (
    <ResolveLink scheme={target.scheme} value={target.value}>
      {name}
    </ResolveLink>
  );
}
