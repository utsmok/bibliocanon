"""OpenAIRE organization records as :class:`~bibliocanon.model.SourceRecord`."""

from __future__ import annotations

from datetime import datetime

from bibliofabric.openaire.models import Organization

from ...model import Link, LinkKind, Pid
from ...organization import OrganizationFacts, split_acronyms
from ...record import SourceRecord
from .ror import fundref_pid, isni_pid

SOURCE = "openaire"

_SAME_SCHEMES = frozenset({"ror", "wikidata", "isni", "grid", "fundref"})
"""OpenAIRE pid schemes that name the organization itself.

Schemes such as ``PIC``, ``OrgReg``, ``orgref``, and ``mag_id`` name the
organization in registries bibliocanon does not model, so they become no
link at all (finding P3).
"""


def _typed_pid(scheme: str, value: str) -> Pid | None:
    """One OpenAIRE pid as a typed pid; ``None`` when it names no modeled scheme."""
    scheme = scheme.lower()
    if scheme not in _SAME_SCHEMES:
        return None
    if scheme == "isni":
        return isni_pid(value)
    if scheme == "fundref":
        return fundref_pid(value)
    return Pid.of(scheme, value)


def to_record(
    model: Organization, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one OpenAIRE organization to a :class:`SourceRecord`.

    A deduplicated record (``openorgs____::`` id) carries the pids of every
    original record that folded into it, and all of them name the same
    organization, so each becomes a ``same`` link.
    """
    if not model.id:
        raise ValueError("OpenAIRE organization without an id")
    links = [Link(kind=LinkKind.SAME, pid=Pid(scheme="openaire", value=model.id))]
    for pid in model.pids:
        typed = _typed_pid(pid.scheme or "", pid.value or "")
        if typed is not None:
            links.append(Link(kind=LinkKind.SAME, pid=typed))
    alternative_names = list(dict.fromkeys(model.alternative_names))
    acronyms, short_names = split_acronyms(
        [model.legal_short_name] if model.legal_short_name else [],
        names=[model.legal_name, *alternative_names],
    )
    facts = OrganizationFacts(
        name=model.legal_name or None,
        other_names=list(dict.fromkeys([*alternative_names, *short_names])) or None,
        acronyms=acronyms or None,
        country=model.country_code,
        website=model.website_url,
        urls=[model.website_url] if model.website_url else None,
        funder=True if model.fundings else None,
    )
    return SourceRecord(
        source=SOURCE,
        record_id=model.id,
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )
