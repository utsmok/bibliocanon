"""Validate to_csl_json output against the official CSL-JSON schema (BC-66)."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from bibliocanon import (
    Location,
    PartialDate,
    PersonRef,
    Pid,
    VenueRef,
    Work,
    WorkType,
    to_csl_json,
)

SCHEMA_PATH = Path(__file__).parent / "fixtures" / "csl-data.json"
VALIDATOR = jsonschema.Draft7Validator(json.loads(SCHEMA_PATH.read_text()))


def _assert_valid_csl(work: Work) -> dict:
    item = to_csl_json(work)
    VALIDATOR.validate([item])
    return item


def test_csl_minimal_work() -> None:
    work = Work(
        canonical_id="urn:biblio:work:doi:10.1000/min",
        identifiers=[Pid(scheme="doi", value="10.1000/min")],
    )
    item = _assert_valid_csl(work)
    assert item["id"] == work.canonical_id
    assert item["type"] == "document"


def test_csl_full_work() -> None:
    work = Work(
        canonical_id="urn:biblio:work:doi:10.1000/full",
        identifiers=[
            Pid(scheme="doi", value="10.1000/full"),
            Pid(scheme="pmid", value="12345678"),
            Pid(scheme="pmcid", value="PMC7654321"),
        ],
        title="Full Record",
        subtitle="With Every Field",
        type=WorkType.ARTICLE,
        venue=VenueRef(
            name="Nature",
            issn_l="0028-0836",
            issns=["0028-0836", "1476-4687"],
        ),
        volume="600",
        issue="7890",
        pages="10-20",
        publisher="Springer Nature",
        abstract="An abstract.",
        language="en",
        keywords=["open science", "metadata"],
        issued=PartialDate(year=2025, month=4, day=2),
        locations=[Location(url="https://example.org/full", primary=True)],
        authors=[
            PersonRef(name="Ana Silva", given="Ana", family="Silva"),
            PersonRef(name="Chen", family="Chen"),
        ],
    )
    item = _assert_valid_csl(work)
    assert item["title"] == "Full Record: With Every Field"
    assert item["DOI"] == "10.1000/full"
    assert item["PMID"] == "12345678"
    assert item["PMCID"] == "PMC7654321"
    assert item["URL"] == "https://example.org/full"
    assert item["issued"] == {"date-parts": [[2025, 4, 2]]}


@pytest.mark.parametrize("work_type", list(WorkType))
def test_csl_all_work_types(work_type: WorkType) -> None:
    work = Work(
        canonical_id=f"urn:biblio:work:doi:10.1000/{work_type.value}",
        identifiers=[Pid(scheme="doi", value=f"10.1000/{work_type.value}")],
        title=f"Sample {work_type.value}",
        type=work_type,
        issued=PartialDate(year=2024),
    )
    _assert_valid_csl(work)


def test_csl_literal_only_authors() -> None:
    work = Work(
        canonical_id="urn:biblio:work:doi:10.1000/corp",
        identifiers=[Pid(scheme="doi", value="10.1000/corp")],
        title="Global Report",
        type=WorkType.REPORT,
        authors=[
            PersonRef(name="World Health Organization"),
            PersonRef(name="CERN Collaboration"),
        ],
    )
    item = _assert_valid_csl(work)
    assert item["author"] == [
        {"literal": "World Health Organization"},
        {"literal": "CERN Collaboration"},
    ]
