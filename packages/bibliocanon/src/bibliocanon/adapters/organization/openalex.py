"""OpenAlex institution and funder records as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bibliofabric.openalex.models import Funder, Institution
from bibliofabric.openalex.models.dehydrated import RelatedInstitution

from ...model import Link, LinkKind, Pid
from ...organization import OrganizationFacts, OrgMetrics, OrgStatus, OrgType
from ...record import SourceRecord
from ..person.openalex import topics_of

SOURCE = "openalex"

_TYPES: dict[str, OrgType] = {
    openalex_type: org_type
    for openalex_type, org_type in (
        ("education", OrgType.EDUCATION),
        ("company", OrgType.COMPANY),
        ("healthcare", OrgType.HEALTHCARE),
        ("nonprofit", OrgType.NONPROFIT),
        ("government", OrgType.GOVERNMENT),
        ("facility", OrgType.FACILITY),
        ("archive", OrgType.ARCHIVE),
        ("other", OrgType.OTHER),
    )
}

_STATUS: dict[str, OrgStatus] = {
    "active": OrgStatus.ACTIVE,
    "inactive": OrgStatus.INACTIVE,
    "withdrawn": OrgStatus.WITHDRAWN,
}

_RELATION_KINDS: dict[str, LinkKind] = {
    "child": LinkKind.PART,
    "parent": LinkKind.PART,
    "successor": LinkKind.VERSION,
    "predecessor": LinkKind.VERSION,
}


def _openalex_pid(raw: str | None) -> Pid | None:
    return Pid.of("openalex", raw)


def _associated_links(institutions: list[RelatedInstitution]) -> list[Link]:
    """Associated institutions as typed links to their ROR or OpenAlex ids.

    Parent and child are ``part`` links, successor and predecessor
    ``version`` links, everything else ``related``. The linked record's ROR
    id wins over its OpenAlex id: relationships join through ROR ids
    (finding P14).
    """
    links: list[Link] = []
    for associated in institutions:
        pid = Pid.of("ror", associated.ror) or _openalex_pid(associated.id)
        if pid is None:
            continue
        kind = _RELATION_KINDS.get(associated.relationship or "", LinkKind.RELATED)
        links.append(Link(kind=kind, pid=pid, relation=associated.relationship))
    return links


def _ids(
    entity: Institution | Funder, id_obj: Any, *, same_ror: bool = True
) -> list[Link]:
    """Every identifier OpenAlex lists names the entity itself.

    ``same_ror=False`` drops the ROR id from the ``same`` links; the funder
    adapter uses it because OpenAlex programme funders share one ROR id.
    """
    links: list[Link] = []
    pid = _openalex_pid(entity.id)
    if pid is not None:
        links.append(Link(kind=LinkKind.SAME, pid=pid))
    ror_candidates = (id_obj.ror if id_obj else None, getattr(entity, "ror", None))
    if same_ror:
        for raw in ror_candidates:
            pid = Pid.of("ror", raw)
            if pid is not None:
                links.append(Link(kind=LinkKind.SAME, pid=pid))
                break
    for scheme in ("grid", "wikidata"):
        pid = Pid.of(scheme, getattr(id_obj, scheme, None) if id_obj else None)
        if pid is not None:
            links.append(Link(kind=LinkKind.SAME, pid=pid))
    return links


def institution_to_record(
    model: Institution, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAlex institution to a :class:`SourceRecord`.

    An OpenAlex institution is a thin layer over a ROR record, so the ROR id
    is a ``same`` link (finding P9: exactly one institution per ROR id).
    """
    if not model.id:
        raise ValueError("OpenAlex institution without an id")
    record_pid = Pid.of("openalex", model.id)
    if record_pid is None:
        raise ValueError(f"OpenAlex institution with a malformed id: {model.id}")
    ids = model.ids
    links = _ids(model, ids) + _associated_links(model.associated_institutions)
    geo = model.geo
    facts = OrganizationFacts(
        name=model.display_name,
        other_names=list(dict.fromkeys(model.display_name_alternatives)) or None,
        acronyms=list(dict.fromkeys(model.display_name_acronyms)) or None,
        types=[_TYPES[model.type]] if model.type in _TYPES else None,
        country=model.country_code,
        city=geo.city if geo else None,
        region=geo.region if geo else None,
        latitude=geo.latitude if geo else None,
        longitude=geo.longitude if geo else None,
        website=model.homepage_url,
        urls=[model.homepage_url] if model.homepage_url else None,
        topics=topics_of(model.topics),
        status=_STATUS.get(model.status or ""),
        metrics=OrgMetrics(
            works_count=model.works_count,
            cited_by_count=model.cited_by_count,
            h_index=model.summary_stats.h_index if model.summary_stats else None,
        ),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=record_pid.value,
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )


def funder_to_record(
    model: Funder, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAlex funder to a :class:`SourceRecord`.

    The FundRef DOI and the OpenAlex F-id are ``same`` links. The ROR id is
    a ``related`` link, never ``same``: OpenAlex splits one agency into
    several programme funders that share ``ids.ror`` (FP7, FP6, and FP5 all
    carry the European Commission's ROR), so a ``same`` ROR link would merge
    programmes that share nothing else. The FundRef DOIs still fold the
    records into the agency's ROR cluster, which lists them itself.
    """
    if not model.id:
        raise ValueError("OpenAlex funder without an id")
    record_pid = Pid.of("openalex", model.id)
    if record_pid is None:
        raise ValueError(f"OpenAlex funder with a malformed id: {model.id}")
    ids = model.ids
    links = _ids(model, ids, same_ror=False)
    fundref_seen: set[str] = set()
    for field_name, raw in (
        ("doi", ids.doi if ids else None),
        ("crossref", ids.crossref if ids else None),
    ):
        if raw is None:
            continue
        text = str(raw).strip()
        if field_name == "crossref" and text.isascii() and text.isdigit():
            text = f"10.13039/{text}"
        pid = Pid.of("doi", text)
        if pid is None or not pid.is_fundref or pid.value in fundref_seen:
            continue
        fundref_seen.add(pid.value)
        links.append(Link(kind=LinkKind.SAME, pid=pid))
    ror = Pid.of("ror", ids.ror) if ids else None
    if ror is not None:
        links.append(Link(kind=LinkKind.RELATED, pid=ror, relation="ror"))
    facts = OrganizationFacts(
        name=model.display_name,
        other_names=list(dict.fromkeys(model.alternate_titles)) or None,
        types=[OrgType.FUNDER],
        funder=True,
        country=model.country_code,
        website=model.homepage_url,
        urls=[model.homepage_url] if model.homepage_url else None,
        metrics=OrgMetrics(
            works_count=model.works_count,
            cited_by_count=model.cited_by_count,
            grants_count=model.awards_count,
            h_index=model.summary_stats.h_index if model.summary_stats else None,
        ),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=record_pid.value,
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )
