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


def test_topics_metrics_and_affiliation_years() -> None:
    [record_] = records("de-by-topics")
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.metrics is not None
    assert facts.metrics.h_index == 19
    assert facts.metrics.i10_index == 32
    assert facts.topics is not None
    assert {t.scheme for t in facts.topics} == {
        "openalex-topic",
        "openalex-subfield",
        "openalex-field",
        "openalex-domain",
    }
    assert ("openalex-topic", "Remote Sensing in Agriculture") in {
        (t.scheme, t.name) for t in facts.topics
    }


def test_affiliations_carry_years_and_country() -> None:
    [record_] = records("de-by-topics")
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None
    by_ror = {a.org.ror: a for a in facts.affiliations}
    itc = by_ror["038v7xb98"]
    twente = by_ror["006hf6230"]
    assert itc.start is not None and itc.start.year == 1998
    assert itc.end is not None and itc.end.year == 2026
    assert twente.start is not None and twente.start.year == 1993
    assert twente.end is not None and twente.end.year == 2026
    assert itc.org.country == "NL" and twente.org.country == "NL"


def test_last_known_institutions_do_not_duplicate_affiliations() -> None:
    # both last-known institutions are already in the affiliation years list
    [record_] = records("de-by-topics")
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None
    assert len(facts.affiliations) == 2
