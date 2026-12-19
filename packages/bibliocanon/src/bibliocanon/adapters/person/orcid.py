"""ORCID record as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from bibliofabric.orcid.models import OrcidRecord
from bibliofabric.orcid.models.person import Person

from bibliocanon.model import (
    Affiliation,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    Pid,
)
from bibliocanon.person import PersonFacts, PersonMetrics
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text
from bibliocanon.work import WorkRef

logger = logging.getLogger(__name__)

SOURCE = "orcid"


_EXT_SCHEMES = {
    "scopus author id": "scopus",
    "isni": "isni",
    "researcherid": "researcherid",
    "researcher id": "researcherid",
    "gnd": "gnd",
}


def _text(wrapped: dict | None) -> str | None:
    if not isinstance(wrapped, dict):
        return None
    return wrapped.get("value") or None


_SELF_RELATIONSHIPS = frozenset({None, "", "self"})
"""ORCID external ids that name the person itself; ``part-of`` ids name something else."""


def _own_links(record: OrcidRecord) -> list[Link]:
    """The record's own identifiers: the iD and every external id it carries.

    An external id only names the person when its relationship is ``self``
    (the XSD default); a ``part-of`` id names something the person belongs
    to and is not a ``same`` link.
    """
    links: dict[tuple[str, str], Link] = {}
    orcid = record.orcid_identifier.path if record.orcid_identifier else None
    if (pid := Pid.of("orcid", orcid)) is not None:
        links[("orcid", pid.value)] = Link(kind=LinkKind.SAME, pid=pid)
    identifiers = record.person.external_identifiers if record.person else None
    for external in (identifiers.external_identifier if identifiers else None) or []:
        relationship = (external.relationship or "").strip().lower() or None
        if relationship not in _SELF_RELATIONSHIPS:
            logger.debug(
                "ORCID external id %s names a %s, not the person; skipped",
                external.type,
                relationship,
            )
            continue
        scheme = _EXT_SCHEMES.get((external.type or "").strip().lower())
        if scheme is None:
            if external.type:
                logger.debug("no pid scheme for ORCID external id %r", external.type)
            continue
        value = external.normalized.value if external.normalized else external.value
        if (pid := Pid.of(scheme, value)) is not None:
            links.setdefault((scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))
    return list(links.values())


_YEAR_RE = re.compile(r"\d{4}", re.ASCII)
_MONTH_DAY_RE = re.compile(r"\d{1,2}", re.ASCII)


def _parse_int(raw: str | None, pattern: re.Pattern[str]) -> int | None:
    if raw is None:
        return None
    text = raw.strip()
    return int(text) if pattern.fullmatch(text) else None


def _date(fuzzy: dict | None) -> PartialDate | None:
    if not isinstance(fuzzy, dict):
        return None
    year = _parse_int(_text(fuzzy.get("year")), _YEAR_RE)
    if year is None:
        return None
    month = _parse_int(_text(fuzzy.get("month")), _MONTH_DAY_RE)
    if month is not None and not 1 <= month <= 12:  # noqa: PLR2004
        month = None
    day = _parse_int(_text(fuzzy.get("day")), _MONTH_DAY_RE) if month else None
    if day is not None and not 1 <= day <= 31:  # noqa: PLR2004
        day = None
    return PartialDate(year=year, month=month, day=day)


def _org(organization: dict) -> OrgRef:
    disambiguated = organization.get("disambiguated-organization") or {}
    ror: str | None = None
    identifier = disambiguated.get("disambiguated-organization-identifier")
    # A ROR-shaped value is a ROR id whatever the declared source: ORCID
    # migrated GRID keys to ROR and some records kept the old source label.
    ror_pid = Pid.of("ror", identifier)
    if ror_pid is not None:
        ror = ror_pid.value
    elif identifier:
        # Ringgold keys have no field on OrgRef; the name stays the tie.
        logger.debug(
            "ORCID organization carries a %s key (%s); only ROR fits OrgRef",
            disambiguated.get("disambiguation-source"),
            identifier,
        )
    address = organization.get("address") or {}
    country = address.get("country")
    return OrgRef(
        name=clean_text(organization.get("name")),
        ror=ror,
        country=country.upper()
        if isinstance(country, str) and country.strip()
        else None,
    )


def _affiliation(summary: dict, wire: str, relation: str) -> Affiliation | None:
    entry = summary.get(f"{wire}-summary")
    if not isinstance(entry, dict):
        return None
    organization = entry.get("organization")
    if not isinstance(organization, dict):
        return None
    return Affiliation(
        org=_org(organization),
        role=clean_text(entry.get("role-title")),
        relation=relation,
        start=_date(entry.get("start-date")),
        end=_date(entry.get("end-date")),
    )


def _affiliations(record: OrcidRecord) -> list[Affiliation] | None:
    activities = record.activities_summary
    if activities is None:
        return None
    found: list[Affiliation] = []
    for section, wire, relation in (
        (activities.employments, "employment", "employment"),
        (activities.educations, "education", "education"),
        (activities.qualifications, "qualification", "education"),
        (activities.memberships, "membership", "membership"),
        (activities.invited_positions, "invited-position", "affiliation"),
        (activities.services, "service", "affiliation"),
        (activities.distinctions, "distinction", "affiliation"),
    ):
        if section is None:
            continue
        found.extend(
            affiliation
            for group in section.affiliation_group or []
            for summary in group.summaries or []
            if (affiliation := _affiliation(summary, wire, relation)) is not None
        )
    return found or None


def _contents(items: Sequence[Any] | None) -> list[str]:
    found: list[str] = []
    for item in items or []:
        text = clean_text(item.content)
        if text:
            found.append(text)
    return found


_KEYWORD_SEPARATOR = re.compile(r"[;,]")
"""ORCID stores a profile's keywords as one comma-joined string."""


def _keywords(items: Sequence[Any] | None) -> list[str]:
    """The keywords, split on the commas and semicolons ORCID joins them with."""
    found: list[str] = []
    for item in _contents(items):
        for part in _KEYWORD_SEPARATOR.split(item):
            text = part.strip()
            if text:
                found.append(text)
    return found


_WORK_ID_SCHEMES = frozenset({"pmid", "pmcid", "arxiv"})
"""External id types of an ORCID work that name the work itself.

``doi`` goes to :attr:`WorkRef.doi`, and ``issn`` and ``source-*`` ids name
the venue or the source, not the work.
"""


def _works(record: OrcidRecord) -> list[WorkRef] | None:
    """One :class:`WorkRef` per ORCID work group, from the works summary."""
    works = record.activities_summary.works if record.activities_summary else None
    if works is None:
        return None
    found: list[WorkRef] = []
    for group in works.group:
        summary = next((item for item in group.work_summary if item), None)
        if summary is None:
            continue
        doi: str | None = None
        ids: list[Pid] = []
        externals = summary.external_ids.external_id if summary.external_ids else []
        for external in externals:
            value = (
                external.normalized.text
                if external.normalized is not None and external.normalized.text
                else external.value
            )
            scheme = (external.type or "").strip().lower()
            if scheme == "doi":
                if doi is None and (pid := Pid.of("doi", value)) is not None:
                    doi = pid.value
            elif scheme in _WORK_ID_SCHEMES:
                pid = Pid.of(scheme, value)
                if pid is not None:
                    ids.append(pid)
        date = summary.publication_date
        found.append(
            WorkRef(
                doi=doi,
                ids=ids,
                title=clean_text(summary.title.text if summary.title else None),
                year=(
                    _parse_int(date.year.text, _YEAR_RE)
                    if date is not None and date.year is not None
                    else None
                ),
                venue=clean_text(
                    summary.journal_title.text if summary.journal_title else None
                ),
            )
        )
    return found or None


def _country(person: Person) -> str | None:
    addresses = person.addresses.address if person.addresses else None
    for address in addresses or []:
        if address.country is not None and address.country.text:
            return address.country.text.upper()
    return None


def _facts(record: OrcidRecord) -> PersonFacts:
    person = record.person
    name = person.name if person is not None else None
    given = name.given_names.text if name is not None and name.given_names else None
    family = name.family_name.text if name is not None and name.family_name else None
    credit = name.credit_name.text if name is not None and name.credit_name else None
    display = credit or " ".join(part for part in (given, family) if part) or None
    keywords = _keywords(
        person.keywords.keyword if person is not None and person.keywords else None
    )
    researcher_urls = person.researcher_urls if person is not None else None
    urls = [
        text
        for item in (researcher_urls.researcher_url if researcher_urls else None) or []
        if item.url is not None and (text := item.url.text)
    ]
    works = record.activities_summary.works if record.activities_summary else None
    biography = person.biography if person is not None else None
    return PersonFacts(
        name=display,
        given=given,
        family=family,
        other_names=(
            _contents(person.other_names.other_name) or None
            if person is not None and person.other_names is not None
            else None
        ),
        affiliations=_affiliations(record),
        country=_country(person) if person is not None else None,
        urls=urls or None,
        keywords=keywords or None,
        works=_works(record),
        biography=(clean_text(biography.content) if biography is not None else None),
        metrics=PersonMetrics(works_count=len(works.group) if works else None),
    )


def to_record(
    model: OrcidRecord, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one ORCID record to a :class:`SourceRecord`."""
    orcid = model.orcid_identifier.path if model.orcid_identifier else None
    if orcid is None:
        raise ValueError("ORCID record without an orcid-identifier")
    return SourceRecord(
        source=SOURCE,
        record_id=orcid,
        fetched_at=fetched_at,
        links=_own_links(model),
        facts=_facts(model),
        response_id=response_id,
    )
