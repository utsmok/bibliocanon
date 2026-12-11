"""Crossref Funder Registry records as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.crossref.models import Funder
from bibliofabric.ror.crosswalk import fundref_doi_from_id

from ...model import Link, LinkKind, Pid
from ...organization import OrganizationFacts, OrgMetrics, OrgType
from ...record import SourceRecord

SOURCE = "crossref"


def _fundref_pid(raw: str) -> Pid:
    """A Funder Registry id (bare or DOI form) as a ``doi`` pid."""
    doi = raw if raw.startswith("10.13039/") else fundref_doi_from_id(raw)
    return Pid(scheme="doi", value=doi)


def _links(funder: Funder, own: Pid) -> list[Link]:
    """The registry DOI is ``same``; redirects and the hierarchy are typed links."""
    links = [Link(kind=LinkKind.SAME, pid=own)]
    links.extend(
        Link(kind=LinkKind.VERSION, pid=_fundref_pid(raw), relation="replaced-by")
        for raw in funder.replaced_by
    )
    links.extend(
        Link(kind=LinkKind.VERSION, pid=_fundref_pid(raw), relation="replaces")
        for raw in funder.replaces
    )
    links.extend(
        Link(kind=LinkKind.PART, pid=_fundref_pid(child_id), relation="child")
        # ``hierarchy`` maps the funder's own id to its child subtree.
        for child_id in ((funder.hierarchy or {}).get(funder.id or "", {}) or {})
    )
    return links


def to_record(
    model: Funder, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one Crossref funder to a :class:`SourceRecord`."""
    if not model.id:
        raise ValueError("Crossref funder without an id")
    own = _fundref_pid(model.id)
    other_names = list(dict.fromkeys(model.alt_names))
    facts = OrganizationFacts(
        name=model.name,
        other_names=other_names or None,
        types=[OrgType.FUNDER],
        funder=True,
        metrics=OrgMetrics(works_count=model.work_count or None),
    )
    return SourceRecord(
        source=SOURCE,
        record_id=own.value,
        fetched_at=fetched_at,
        links=_links(model, own),
        facts=facts,
        response_id=response_id,
    )
