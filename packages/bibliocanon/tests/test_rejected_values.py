"""Field checks: a value that cannot be right never becomes the canonical value.

A rejected value stays in the provenance with its reason and lists as a
conflict-level discrepancy, so it can be reported to its source.
"""

import re
from datetime import UTC, datetime
from typing import Any

from bibliocanon import (
    Link,
    LinkKind,
    Pid,
    VenueFacts,
    correction_payload,
    discrepancies,
    fuse,
)
from bibliocanon.model import ConflictLevel
from bibliocanon.record import SourceRecord
from bibliocanon.venue import Venue
from bibliocanon.vocab import country_of, homepage_problem

FETCHED_AT = datetime(2026, 12, 20, tzinfo=UTC)
ISSN = "0001-6764"


def _venue(*facts: tuple[str, Any]) -> Venue:
    pid = Pid.of("issn", ISSN)
    assert pid is not None
    records = [
        SourceRecord(
            source=source,
            record_id=ISSN,
            fetched_at=FETCHED_AT,
            links=[Link(kind=LinkKind.SAME, pid=pid)],
            facts=fact,
        )
        for source, fact in facts
    ]
    [venue] = fuse(records)
    assert isinstance(venue, Venue)
    return venue


def test_a_code_outside_iso_3166_loses_to_a_lower_ranked_source() -> None:
    venue = _venue(
        ("issn", VenueFacts(name="Acta physiologica latinoamericana", country="II")),
        ("openalex", VenueFacts(country="AR")),
    )
    assert venue.country == "AR"
    entry = venue.provenance["country"]
    assert entry.chosen == ["openalex"]
    assert entry.conflict is ConflictLevel.NONE
    assert entry.rejected["issn"].value == "II"

    [item] = discrepancies([venue], fields=["country"])
    assert item.level is ConflictLevel.CONFLICT
    assert item.dissent == ["issn"]
    assert set(item.rejected) == {"issn"}
    assert all(item.rejected.values())  # every rejection carries its reason
    assert item.values == {"openalex": "AR", "issn": "II"}


def test_only_rejected_values_leave_the_field_empty_but_reported() -> None:
    venue = _venue(
        (
            "openalex",
            VenueFacts(homepage="http://books.google.com/books?id=trY_AQAAIAAJ"),
        ),
    )
    assert venue.homepage is None
    [item] = discrepancies([venue], fields=["homepage"])
    assert item.chosen == []
    text = correction_payload(item, entity=venue)["openalex"]
    assert "http://books.google.com/books?id=trY_AQAAIAAJ" in text
    assert item.rejected["openalex"] in text
    assert all(item.rejected.values())
    [should] = [
        line for line in text.splitlines() if line.startswith("What it should be:")
    ]
    assert "books.google" not in should
    # The draft still asks for no value, not for an unrelated replacement.
    assert re.search(r"\bno\b", should, re.IGNORECASE)


def test_a_catalogue_link_is_rejected_beside_a_working_homepage() -> None:
    venue = _venue(
        ("issn", VenueFacts(homepage="http://firstsearch.oclc.org/journal=0001-2491")),
        ("doaj", VenueFacts(homepage="https://www.ashrae.org/journal")),
    )
    assert venue.homepage == "https://www.ashrae.org/journal"
    [item] = discrepancies([venue], fields=["homepage"])
    payload = correction_payload(item, entity=venue)
    assert "issn" in item.rejected
    assert set(payload) == {"issn"}


def test_homepage_problem_keeps_publisher_sites() -> None:
    assert homepage_problem("https://link.springer.com/journal/13174") is None
    assert homepage_problem("https://www.jstor.org/journal/aaupbulletin") is None
    assert homepage_problem("http://search.ebscohost.com/direct.asp?db=a9h") is not None
    assert (
        homepage_problem("https://sfx.example.edu/openurl?issn=1234-5678") is not None
    )


def test_country_of_drops_unassigned_codes() -> None:
    assert country_of("ii") is None
    assert country_of("nl") == "NL"
    assert country_of("Netherlands") == "NL"
