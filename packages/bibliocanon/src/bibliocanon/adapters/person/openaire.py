"""OpenAIRE person records as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

import logging
from datetime import datetime

from bibliofabric.openaire.models import Person

from bibliocanon.model import Link, LinkKind, Pid, Topic
from bibliocanon.person import PersonFacts
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text

logger = logging.getLogger(__name__)

SOURCE = "openaire"

_KEYWORD_SCHEMES = frozenset({"", "keyword"})
"""Subject schemes that are free keywords; every other scheme is controlled."""


def _subjects(person: Person) -> tuple[list[str] | None, list[Topic] | None]:
    """Split the person's subjects into free keywords and controlled topics."""
    keywords: list[str] = []
    topics: list[Topic] = []
    for entry in person.subject or []:
        value = clean_text(entry.value)
        if not value:
            continue
        scheme = (entry.scheme or "").strip().lower()
        if scheme in _KEYWORD_SCHEMES:
            keywords.append(value)
        else:
            topics.append(Topic(name=value, scheme=scheme))
    return keywords or None, topics or None


_PID_SCHEMES = {
    "scopus author id": "scopus",
    "scopus": "scopus",
    "researcherid": "researcherid",
    "researcher id": "researcherid",
    "isni": "isni",
}


def _links(person: Person) -> list[Link]:
    """The ORCID and every typed pid that names the person."""
    links: dict[tuple[str, str], Link] = {}
    if (orcid := Pid.of("orcid", person.orcid)) is not None:
        links[("orcid", orcid.value)] = Link(kind=LinkKind.SAME, pid=orcid)
    for pid in person.pid or []:
        scheme = _PID_SCHEMES.get((pid.type_label or "").strip().lower())
        if scheme is None:
            if pid.type_label and pid.type_label.strip().lower() != "orcid":
                logger.debug("no pid scheme for OpenAIRE pid type %r", pid.type_label)
            continue
        value = pid.value.strip()
        if (typed := Pid.of(scheme, value)) is not None:
            links.setdefault((scheme, typed.value), Link(kind=LinkKind.SAME, pid=typed))
    return list(links.values())


def to_record(
    model: Person, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAIRE person to a :class:`SourceRecord`.

    The record id is the ORCID, the key the source itself looks the person up
    by; the internal OpenAIRE id is an aggregation artifact.

    Raises:
        ValueError: the person carries no ORCID.
    """
    if model.orcid is None:
        raise ValueError(f"OpenAIRE person without an ORCID: {model.id}")
    given = model.given_name or None
    family = model.family_name or None
    alternatives = [clean_text(name) for name in model.alternative_names or []]
    biography = clean_text(model.biography) if model.biography else None
    keywords, topics = _subjects(model)
    return SourceRecord(
        source=SOURCE,
        record_id=model.orcid,
        fetched_at=fetched_at,
        links=_links(model),
        facts=PersonFacts(
            name=model.full_name or None,
            given=given,
            family=family,
            other_names=[name for name in alternatives if name] or None,
            keywords=keywords,
            topics=topics,
            biography=biography,
        ),
        response_id=response_id,
    )
