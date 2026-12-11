"""OpenAlex author adapter tests against captured /authors responses."""

import pytest

from bibliocanon.adapters.person.openalex import SOURCE, to_record
from bibliocanon.model import LinkKind
from bibliocanon.person import PersonFacts

from .conftest import DE_BY, FETCHED_AT, MAO, WANG, openalex_authors

WANG_GARBAGE_PROFILE = "A5006478489"
WANG_MAIN_PROFILE = "A5100779393"
DE_BY_PROFILE = "A5053690284"


def records(name: str):
    return [
        to_record(author, fetched_at=FETCHED_AT) for author in openalex_authors(name)
    ]


def links(record_) -> dict[str, str]:
    return {str(link.pid): link.kind for link in record_.links}


def test_de_by_profile() -> None:
    [record_] = records(DE_BY)
    assert record_.source == SOURCE == "openalex"
    assert record_.record_id == DE_BY_PROFILE
    found = links(record_)
    # the A-id is a same link because the profile carries the ORCID
    assert found[f"openalex:{DE_BY_PROFILE}"] is LinkKind.SAME
    assert found[f"orcid:{DE_BY}"] is LinkKind.SAME
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.name == "Rolf A. de By"
    assert facts.given == "Rolf A." and facts.family == "de By"
    assert facts.other_names is not None and "R. A. de By" in facts.other_names
    assert facts.country == "NL"
    assert facts.metrics is not None and facts.metrics.works_count == 148
    assert facts.observed_orcids is None
    assert facts.affiliations is not None
    rors = {a.org.ror for a in facts.affiliations}
    # the ITC record that merged into Twente and Twente itself
    assert rors == {"038v7xb98", "006hf6230"}
    assert all(a.relation == "affiliation" for a in facts.affiliations)


def test_affiliation_start_year_from_years() -> None:
    facts = records(DE_BY)[0].facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None
    for affiliation in facts.affiliations:
        assert affiliation.start is not None
        assert affiliation.start.month is None and affiliation.start.day is None


def test_wang_garbage_observed_orcids() -> None:
    [record_] = [r for r in records(WANG) if r.record_id == WANG_GARBAGE_PROFILE]
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.name == "Ce Wang"
    assert facts.observed_orcids is not None
    # the profile is observed with many other iDs besides its own; its own
    # ORCID never appears in the observed list
    assert len(facts.observed_orcids) == 12
    assert WANG not in facts.observed_orcids
    assert facts.observed_orcids[0] == "0009-0006-3935-9231"


def test_one_orcid_several_profiles() -> None:
    split = records(MAO)
    assert len(split) == 2
    assert {r.record_id for r in split} == {"A5055895651", "A5122935407"}
    for record_ in split:
        assert links(record_)[f"orcid:{MAO}"] is LinkKind.SAME


def test_or_batch_attributes_each_profile_to_its_orcid() -> None:
    batch = records("or-batch")
    assert len(batch) == 3
    by_orcid = {}
    for record_ in batch:
        assert record_.links[1].kind is LinkKind.SAME
        by_orcid.setdefault(record_.links[1].pid.value, []).append(record_)
    assert set(by_orcid) == {DE_BY, MAO}
    assert len(by_orcid[MAO]) == 2


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (WANG, 9),
        (DE_BY, 1),
        ("or-batch", 3),
    ],
)
def test_author_counts(name: str, expected: int) -> None:
    assert len(records(name)) == expected
