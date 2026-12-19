"""Unit tests for ROR affiliation suggestion (BC-12)."""

from __future__ import annotations

import httpx
import pytest
from bibliofabric.ror import RorClient, RorSettings
from pytest_httpx import HTTPXMock

from bibliocanon import (
    Affiliation,
    AffiliationSuggestion,
    Canon,
    OrgRef,
    Person,
    PersonRef,
    Pid,
    Work,
    suggest_affiliation_rors,
)


def _ror_payload(items: list[dict]) -> dict:
    return {"number_of_results": len(items), "time_taken": 1, "items": items}


async def test_suggest_affiliation_rors_filters_dedupes_and_preserves_entities(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url="https://api.ror.org/v2/organizations?affiliation=University+of+Twente",
        json=_ror_payload(
            [
                {
                    "substring": "University of Twente",
                    "score": 0.99,
                    "matching_type": "PHRASE",
                    "chosen": True,
                    "organization": {
                        "id": "https://ror.org/006hf6230",
                        "names": [
                            {
                                "value": "University of Twente",
                                "types": ["ror_display"],
                            }
                        ],
                    },
                },
                {
                    "substring": "University",
                    "score": 0.5,
                    "matching_type": "COMMON TERMS",
                    "chosen": False,
                    "organization": {
                        "id": "https://ror.org/000000001",
                        "names": [{"value": "Other Uni", "types": ["ror_display"]}],
                    },
                },
            ]
        ),
    )
    httpx_mock.add_response(
        url="https://api.ror.org/v2/organizations?affiliation=Bad+Match+Org",
        json=_ror_payload(
            [
                {
                    "substring": "Bad Match Org",
                    "score": 0.8,
                    "matching_type": "EXACT",
                    "chosen": True,
                    "organization": {
                        "id": "not-a-ror-id",
                        "names": [{"value": "Invalid", "types": ["ror_display"]}],
                    },
                }
            ]
        ),
    )

    work = Work(
        canonical_id="urn:biblio:work:doi:10.1000/test",
        identifiers=[Pid(scheme="doi", value="10.1000/test")],
        authors=[
            PersonRef(
                name="Ana Silva",
                affiliations=[
                    OrgRef(name="  University   of Twente  "),
                    OrgRef(name="Already Linked", ror="029s44460"),
                    OrgRef(name="   "),
                ],
            ),
            PersonRef(
                name="Bo Chen",
                affiliations=[
                    OrgRef(name="university of twente"),
                    OrgRef(name="Bad Match Org"),
                ],
            ),
        ],
    )
    person = Person(
        canonical_id="urn:biblio:person:orcid:0000-0002-1825-0097",
        identifiers=[Pid(scheme="orcid", value="0000-0002-1825-0097")],
        affiliations=[Affiliation(org=OrgRef(name="University of Twente"))],
    )

    http = httpx.AsyncClient()
    client = RorClient(
        settings=RorSettings(_env_file=None, mailto="test@example.org"),
        http_client=http,
    )
    try:
        suggestions = await suggest_affiliation_rors([work, person], client=client)
        # Injected client stays open.
        assert not http.is_closed
    finally:
        await client.aclose()
        await http.aclose()

    # Only two unique affiliation lookups were sent to ROR.
    assert len(httpx_mock.get_requests()) == 2

    assert suggestions == [
        AffiliationSuggestion(
            affiliation="University   of Twente",
            ror="006hf6230",
            name="University of Twente",
            score=0.99,
            matching_type="PHRASE",
            source="ror",
            method="single_search",
            chosen=True,
            entity_id=work.canonical_id,
            author_index=0,
        ),
        AffiliationSuggestion(
            affiliation="university of twente",
            ror="006hf6230",
            name="University of Twente",
            score=0.99,
            matching_type="PHRASE",
            source="ror",
            method="single_search",
            chosen=True,
            entity_id=work.canonical_id,
            author_index=1,
        ),
        AffiliationSuggestion(
            affiliation="University of Twente",
            ror="006hf6230",
            name="University of Twente",
            score=0.99,
            matching_type="PHRASE",
            source="ror",
            method="single_search",
            chosen=True,
            entity_id=person.canonical_id,
            author_index=None,
        ),
    ]

    # Entities are never mutated.
    assert work.authors is not None
    assert work.authors[0].affiliations[0].ror is None
    assert work.authors[1].affiliations[0].ror is None
    assert person.affiliations is not None
    assert person.affiliations[0].org.ror is None


async def test_suggest_affiliation_rors_no_candidates_skips_client() -> None:
    work = Work(
        canonical_id="urn:biblio:work:doi:10.1000/empty",
        identifiers=[Pid(scheme="doi", value="10.1000/empty")],
        authors=[
            PersonRef(
                name="Ana Silva",
                affiliations=[OrgRef(name="Linked", ror="006hf6230")],
            )
        ],
    )
    assert await suggest_affiliation_rors([work]) == []


async def test_suggest_affiliation_rors_invalid_concurrency() -> None:
    with pytest.raises(ValueError, match="concurrency"):
        await suggest_affiliation_rors([], concurrency=0)


async def test_canon_suggest_affiliation_rors_forwards_client(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url="https://api.ror.org/v2/organizations?affiliation=CERN",
        json=_ror_payload(
            [
                {
                    "substring": "CERN",
                    "score": 1.0,
                    "matching_type": "EXACT",
                    "chosen": True,
                    "organization": {
                        "id": "https://ror.org/01ggx4157",
                        "names": [{"value": "CERN", "types": ["ror_display"]}],
                    },
                }
            ]
        ),
    )
    work = Work(
        canonical_id="urn:biblio:work:doi:10.1000/cern",
        identifiers=[Pid(scheme="doi", value="10.1000/cern")],
        authors=[PersonRef(name="Ada", affiliations=[OrgRef(name="CERN")])],
    )
    http = httpx.AsyncClient()
    client = RorClient(
        settings=RorSettings(_env_file=None, mailto="test@example.org"),
        http_client=http,
    )
    try:
        async with Canon(clients={"ror": client}) as canon:
            suggestions = await canon.suggest_affiliation_rors([work])
        assert not http.is_closed
    finally:
        await client.aclose()
        await http.aclose()

    assert len(suggestions) == 1
    assert suggestions[0].ror == "01ggx4157"
    assert suggestions[0].name == "CERN"
