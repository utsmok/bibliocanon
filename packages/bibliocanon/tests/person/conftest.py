"""Fixture loaders for the person adapter tests."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.openaire.models import Person
from bibliofabric.openalex.models import Author
from bibliofabric.orcid.models import OrcidRecord
from bibliofabric.sparql import SparqlBindingValue

from bibliocanon.adapters.person.wikidata import (
    WikidataPerson,
    person_from_rows,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "person"
FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)

WANG = "0000-0002-9729-9592"
DE_BY = "0000-0002-8921-2960"
SCHUBERTH = "0000-0002-2110-9086"
LOHSE = "0000-0003-4138-2255"
MAO = "0000-0001-6039-0520"
ZAIDAN = "0000-0001-7813-3362"
PIWOWAR = "0000-0003-1613-5981"


def load(name: str):
    return json.loads((FIXTURES / name).read_text())


def orcid_record(orcid: str) -> OrcidRecord:
    return OrcidRecord.model_validate(load(f"orcid/{orcid}.json"))


def openalex_authors(name: str) -> list[Author]:
    return [Author.model_validate(a) for a in load(f"openalex/{name}.json")["results"]]


def openaire_person(orcid: str) -> Person:
    return Person.model_validate(load("openaire/orcids.json")[orcid])


def wikidata_persons() -> dict[str, WikidataPerson]:
    """One parsed item per Wikidata QID; an ORCID can sit on two items."""
    return wikidata_persons_of("orcids.json")


def wikidata_persons_of(name: str) -> dict[str, WikidataPerson]:
    """One parsed item per Wikidata QID; an ORCID can sit on two items."""
    return wikidata_persons_of_rows(load(f"wikidata/{name}")["results"]["bindings"])


def wikidata_persons_of_rows(rows: list[dict]) -> dict[str, WikidataPerson]:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["item"]["value"], []).append(row)
    found = {}
    for item_rows in grouped.values():
        typed = [
            {
                name: SparqlBindingValue.model_validate(value)
                for name, value in row.items()
            }
            for row in item_rows
        ]
        person = person_from_rows(typed)
        assert person is not None
        found[person.qid] = person
    return found
