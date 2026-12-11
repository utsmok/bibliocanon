"""Helpers the project adapters share."""

from __future__ import annotations

from bibliocanon.model import Link, LinkKind, OrgRef, PartialDate, PersonRef, Pid
from bibliocanon.project import award_pid, funder_code
from bibliocanon.vocab import clean_text


def dates(
    start: PartialDate | None, end: PartialDate | None
) -> tuple[PartialDate | None, PartialDate | None]:
    """The project dates; an end that ends before its start is a source
    error and is dropped.

    A partial end is compared with its last possible day, so a same-year
    end (``2024-09`` after ``2024-03``) is kept, not misread as January 1.
    """
    if (
        start is not None
        and end is not None
        and (end.year, end.month or 12, end.day or 31)
        < (start.year, start.month or 1, start.day or 1)
    ):
        return start, None
    return start, end


def award_link(
    *,
    fundref: str | None = None,
    ror: str | None = None,
    name: str | None = None,
    code: str | None = None,
) -> Link | None:
    """The ``same`` link for the ``award`` pid of one funding statement.

    ``None`` when the funder and the code together name no award: an unknown
    code names a programme, and an unknown funder cannot share the key.
    """
    funder = funder_code(fundref=fundref, ror=ror, name=name)
    pid = award_pid(funder, code)
    if pid is None:
        return None
    return Link(kind=LinkKind.SAME, pid=pid)


def org(name: str | None, ror: str | None) -> OrgRef | None:
    """An :class:`OrgRef` from a source name and ROR url or id; ``None`` when empty."""
    ror_pid = Pid.of("ror", ror)
    cleaned = clean_text(name)
    if cleaned is None and ror_pid is None:
        return None
    return OrgRef(name=cleaned, ror=ror_pid.value if ror_pid is not None else None)


def person(
    *,
    given: str | None = None,
    family: str | None = None,
    name: str | None = None,
    orcid: str | None = None,
) -> PersonRef | None:
    """A :class:`PersonRef` from a source's name parts; ``None`` without a name."""
    cleaned = clean_text(name)
    parts = [part for part in (clean_text(given), clean_text(family)) if part]
    display = " ".join(parts) if parts else cleaned
    if not display:
        return None
    orcid_pid = Pid.of("orcid", orcid)
    return PersonRef(
        name=display,
        given=clean_text(given),
        family=clean_text(family),
        orcid=orcid_pid.value if orcid_pid is not None else None,
    )


__all__ = ["award_link", "org", "person"]
