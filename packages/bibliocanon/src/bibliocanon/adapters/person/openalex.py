"""OpenAlex author records as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

import logging
from datetime import datetime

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
from bibliofabric.openalex.models import Author

logger = logging.getLogger(__name__)

SOURCE = "openalex"


def _record_id(author: Author) -> str | None:
    ids = author.ids
    if ids is None or not ids.openalex:
        return None
    pid = Pid.of("openalex", ids.openalex)
    return pid.value if pid is not None else None


PARTICLES = frozenset(
    [
        "de",
        "van",
        "von",
        "der",
        "den",
        "la",
        "le",
        "del",
        "di",
        "da",
        "dos",
        "ter",
        "el",
        "al",
        "bin",
        "abu",
    ]
)


def _split_display(name: str) -> tuple[str | None, str | None]:
    """Split a display name; a trailing particle ("de By") stays with the family."""
    given, _, family = name.strip().rpartition(" ")
    if given and family:
        head, _, particle = given.rpartition(" ")
        if particle.casefold() in PARTICLES:
            return head or None, f"{particle} {family}"
    return given or None, family or None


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
    for entry in author.affiliations or []:
        institution = entry.institution
        if institution is None or institution.display_name is None:
            continue
        ror_pid = Pid.of("ror", institution.ror)
        found.append(
            Affiliation(
                org=OrgRef(
                    name=institution.display_name,
                    ror=ror_pid.value if ror_pid is not None else None,
                ),
                relation="affiliation",
                start=PartialDate(year=min(entry.years)) if entry.years else None,
            )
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
        _split_display(model.display_name) if model.display_name else (None, None)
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
            metrics=PersonMetrics(
                works_count=model.works_count, cited_by_count=model.cited_by_count
            ),
        ),
        response_id=response_id,
    )
