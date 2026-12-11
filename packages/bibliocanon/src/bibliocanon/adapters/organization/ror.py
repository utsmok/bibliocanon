"""ROR organization records as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.ror.crosswalk import fundref_doi_from_id
from bibliofabric.ror.models import Organization

from ...model import Link, LinkKind, Pid
from ...organization import OrganizationFacts, OrgStatus, OrgType
from ...record import SourceRecord

SOURCE = "ror"

_TYPES: dict[str, OrgType] = {
    ror_type: org_type
    for ror_type, org_type in (
        ("archive", OrgType.ARCHIVE),
        ("company", OrgType.COMPANY),
        ("education", OrgType.EDUCATION),
        ("facility", OrgType.FACILITY),
        ("government", OrgType.GOVERNMENT),
        ("healthcare", OrgType.HEALTHCARE),
        ("nonprofit", OrgType.NONPROFIT),
        ("funder", OrgType.FUNDER),
        ("other", OrgType.OTHER),
    )
}

_STATUS: dict[str, OrgStatus] = {
    "active": OrgStatus.ACTIVE,
    "inactive": OrgStatus.INACTIVE,
    "withdrawn": OrgStatus.WITHDRAWN,
}

_RELATIONS: dict[str, LinkKind] = {
    "parent": LinkKind.PART,
    "child": LinkKind.PART,
    "successor": LinkKind.VERSION,
    "predecessor": LinkKind.VERSION,
    "related": LinkKind.RELATED,
}


def fundref_pid(raw: str) -> Pid | None:
    """A FundRef registry id (``501100003246``) as a ``doi`` pid."""
    try:
        return Pid(scheme="doi", value=fundref_doi_from_id(raw))
    except ValueError:
        return None


def isni_pid(raw: str) -> Pid | None:
    """The compact 16-character ISNI as a pid."""
    return Pid.of("isni", raw)


def _same_links(org: Organization) -> list[Link]:
    """Every identifier ROR lists for the record names the entity itself."""
    links: list[Link] = []
    ror_id = Pid.of("ror", org.id) if org.id else None
    if ror_id is not None:
        links.append(Link(kind=LinkKind.SAME, pid=ror_id))
    for external_id in org.external_ids:
        id_type = (external_id.type or "").lower()
        for raw in external_id.all:
            if id_type == "fundref":
                pid = fundref_pid(raw)
            elif id_type == "isni":
                pid = isni_pid(raw)
            else:
                pid = Pid.of(id_type, raw)
            if pid is not None:
                links.append(Link(kind=LinkKind.SAME, pid=pid))
    return links


def _relations(org: Organization) -> list[Link]:
    """Parent, child, successor, predecessor, and related records as typed links."""
    links: list[Link] = []
    for relationship in org.relationships:
        kind = _RELATIONS.get(relationship.type or "", LinkKind.RELATED)
        pid = Pid.of("ror", relationship.id) if relationship.id else None
        if pid is None:
            continue
        links.append(Link(kind=kind, pid=pid, relation=relationship.type))
    return links


def to_record(
    model: Organization, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one ROR organization to a :class:`SourceRecord`."""
    if not model.id:
        raise ValueError("ROR record without an id")
    ror_id = Pid.of("ror", model.id)
    if ror_id is None:  # unreachable: model.id is a ROR record URL
        raise ValueError(f"ROR record with a malformed id: {model.id}")
    display = model.display_name
    other_names = list(
        dict.fromkeys(
            name.value
            for name in model.names
            if name.value and name.value != display and "acronym" not in name.types
        )
    )
    acronyms = list(
        dict.fromkeys(
            name.value for name in model.names if name.value and "acronym" in name.types
        )
    )
    types = [_TYPES[ror_type] for ror_type in model.types if ror_type in _TYPES]
    location = next((loc.geonames_details for loc in model.locations if loc), None)
    website = next(
        (link.value for link in model.links if link.type == "website" and link.value),
        None,
    )
    urls = [link.value for link in model.links if link.value]
    facts = OrganizationFacts(
        name=display,
        other_names=other_names or None,
        acronyms=acronyms or None,
        types=types or None,
        funder=True if "funder" in model.types else None,
        country=location.country_code if location else None,
        city=location.name if location else None,
        region=location.country_subdivision_name if location else None,
        latitude=location.lat if location else None,
        longitude=location.lng if location else None,
        domains=list(dict.fromkeys(model.domains)) or None,
        website=website,
        urls=list(dict.fromkeys(urls)) or None,
        established=model.established,
        status=_STATUS.get(model.status or ""),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=ror_id.value,
        fetched_at=fetched_at,
        links=_same_links(model) + _relations(model),
        facts=facts,
        response_id=response_id,
    )
