"""OpenAlex author records as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

import logging
from datetime import datetime

from bibliofabric import SafeList
from bibliofabric.openalex.models import Author, TopicCount

from bibliocanon.model import (
    Affiliation,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    Pid,
    Topic,
)
from bibliocanon.person import PersonFacts, PersonMetrics
from bibliocanon.record import SourceRecord
from bibliocanon.rules import org_key
from bibliocanon.vocab import split_name

logger = logging.getLogger(__name__)

SOURCE = "openalex"


def _record_id(author: Author) -> str | None:
    ids = author.ids
    if ids is None or not ids.openalex:
        return None
    pid = Pid.of("openalex", ids.openalex)
    return pid.value if pid is not None else None


def _orcid(author: Author) -> str | None:
    """The ORCID the profile itself carries, in hyphenated form."""
    raw = author.orcid
    if raw is None and author.ids is not None:
        raw = author.ids.orcid
    if raw is None:
        return None
    pid = Pid.of("orcid", raw)
    return pid.value if pid is not None else None


def _links(author: Author, orcid: str) -> list[Link]:
    """The A-id is a ``same`` link only because the profile carries the ORCID."""
    record_id = _record_id(author)
    if record_id is None:
        return []
    links = [Link(kind=LinkKind.SAME, pid=Pid(scheme="openalex", value=record_id))]
    links.append(Link(kind=LinkKind.SAME, pid=Pid(scheme="orcid", value=orcid)))
    return links


def _affiliations(author: Author) -> list[Affiliation] | None:
    found: list[Affiliation] = []
    keys: set[object] = set()
    for entry in author.affiliations or []:
        institution = entry.institution
        if institution is None or institution.display_name is None:
            continue
        ror_pid = Pid.of("ror", institution.ror)
        org = OrgRef(
            name=institution.display_name,
            ror=ror_pid.value if ror_pid is not None else None,
            country=(
                institution.country_code.upper() if institution.country_code else None
            ),
        )
        keys.add(org_key(org))
        found.append(
            Affiliation(
                org=org,
                relation="affiliation",
                start=PartialDate(year=min(entry.years)) if entry.years else None,
                end=PartialDate(year=max(entry.years)) if entry.years else None,
            )
        )
    for institution in author.last_known_institutions or []:
        if institution.display_name is None:
            continue
        ror_pid = Pid.of("ror", institution.ror)
        org = OrgRef(
            name=institution.display_name,
            ror=ror_pid.value if ror_pid is not None else None,
            country=(
                institution.country_code.upper() if institution.country_code else None
            ),
        )
        if org_key(org) in keys:
            continue
        keys.add(org_key(org))
        found.append(Affiliation(org=org, relation="affiliation"))
    return found or None


def _id_tail(raw: str | None) -> str | None:
    return raw.rstrip("/").rsplit("/", 1)[-1] if raw else None


def topics_of(counts: SafeList[TopicCount]) -> list[Topic] | None:
    """OpenAlex topics with their subfield, field, and domain as topics.

    Shared with the organization adapter; institutions and authors carry the
    same :class:`TopicCount` shape.
    """
    found: list[Topic] = []
    for count in counts:
        if count.display_name:
            found.append(
                Topic(
                    name=count.display_name,
                    scheme="openalex-topic",
                    id=_id_tail(count.id),
                    score=count.score,
                )
            )
        for scheme, level in (
            ("openalex-subfield", count.subfield),
            ("openalex-field", count.field),
            ("openalex-domain", count.domain),
        ):
            if level is not None and level.display_name:
                found.append(
                    Topic(name=level.display_name, scheme=scheme, id=_id_tail(level.id))
                )
    return found or None


def _observed_orcids(author: Author, own: str) -> list[str] | None:
    """Other ORCIDs the profile is observed with: an upstream split or merge."""
    seen = {own}
    observed: list[str] = []
    candidates = list(author.observed_orcids or [])
    if author.ids is not None:
        candidates.extend(author.ids.observed_orcids or [])
    for raw in candidates:
        pid = Pid.of("orcid", raw)
        if pid is not None and pid.value not in seen:
            seen.add(pid.value)
            observed.append(pid.value)
    return observed or None


def to_record(
    model: Author, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAlex author to a :class:`SourceRecord`.

    Raises:
        ValueError: the author carries no OpenAlex id, or no ORCID, so the
            record cannot be attributed to the person it was fetched for.
    """
    record_id = _record_id(model)
    orcid = _orcid(model)
    if record_id is None or orcid is None:
        raise ValueError(f"OpenAlex author without an id or ORCID: {model.id}")
    given, family = (
        split_name(model.display_name) if model.display_name else (None, None)
    )
    return SourceRecord(
        source=SOURCE,
        record_id=record_id,
        fetched_at=fetched_at,
        links=_links(model, orcid),
        facts=PersonFacts(
            name=model.display_name,
            given=given,
            family=family,
            other_names=model.display_name_alternatives or None,
            affiliations=_affiliations(model),
            country=model.last_known_institutions[0].country_code
            if model.last_known_institutions
            else None,
            observed_orcids=_observed_orcids(model, orcid),
            topics=topics_of(model.topics),
            metrics=PersonMetrics(
                works_count=model.works_count,
                cited_by_count=model.cited_by_count,
                h_index=model.summary_stats.h_index if model.summary_stats else None,
                i10_index=model.summary_stats.i10_index
                if model.summary_stats
                else None,
            ),
        ),
        response_id=response_id,
    )
