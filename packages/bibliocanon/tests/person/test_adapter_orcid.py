"""ORCID adapter tests against captured /record responses."""

import json

from bibliofabric.orcid.models import OrcidRecord

from bibliocanon.adapters.person.orcid import SOURCE, to_record
from bibliocanon.model import LinkKind
from bibliocanon.person import PersonFacts

from .conftest import (
    DE_BY,
    FETCHED_AT,
    PIWOWAR,
    SCHUBERTH,
    WANG,
    load,
    orcid_record,
)

WORK_GROUPS_KEPT = 3


def record(orcid: str):
    return to_record(orcid_record(orcid), fetched_at=FETCHED_AT)


def links(record_) -> dict[str, str]:
    return {str(link.pid): link.kind for link in record_.links}


def test_own_external_identifiers() -> None:
    record_ = record(SCHUBERTH)
    assert record_.source == SOURCE == "orcid"
    assert record_.record_id == SCHUBERTH
    found = links(record_)
    assert found[f"orcid:{SCHUBERTH}"] is LinkKind.SAME
    assert found["researcherid:B-4606-2017"] is LinkKind.SAME
    # the record carries the same Scopus id twice; it links once
    assert found["scopus:57190884819"] is LinkKind.SAME
    assert len([pid for pid in found if pid.startswith("scopus:")]) == 1
    # "Loop profile" has no pid scheme and must not become a link
    assert not any(pid == "researcherid:576562" or "576562" in pid for pid in found)
    assert record(SCHUBERTH).facts.name == "Florian Schuberth"


def test_employments_with_ror() -> None:
    facts = record(SCHUBERTH).facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None and len(facts.affiliations) == 5
    first = facts.affiliations[0]
    assert first.relation == "employment"
    assert first.org.name == "University of Twente"
    assert first.org.ror == "006hf6230"
    dated = [a for a in facts.affiliations if a.start is not None]
    assert dated and all(a.relation == "employment" for a in dated)
    assert str(dated[0].start).startswith("20")


def test_name_urls_keywords_biography_country_metrics() -> None:
    facts = record(SCHUBERTH).facts
    assert isinstance(facts, PersonFacts)
    assert facts.given == "Florian" and facts.family == "Schuberth"
    assert facts.country == "NL"
    assert facts.urls is not None and "florianschuberth.com" in facts.urls[0]
    assert facts.keywords is not None and len(facts.keywords) == 4
    assert facts.metrics is not None
    # the captured response is trimmed to the first three work groups
    assert facts.metrics.works_count == WORK_GROUPS_KEPT


def test_comma_joined_keywords_split() -> None:
    # ORCID stores this profile's keywords as one comma-joined string
    facts = record(PIWOWAR).facts
    assert isinstance(facts, PersonFacts)
    assert facts.keywords == [
        "OurResearch",
        "Unpaywall",
        "Unsub",
        "Impactstory",
        "open access",
        "open science",
        "open data",
    ]


def test_semicolon_joined_keywords_split() -> None:
    facts = to_record(orcid_record("0000-0001-9888-6919"), fetched_at=FETCHED_AT).facts
    assert isinstance(facts, PersonFacts)
    assert facts.keywords == [
        "laser cooling",
        "atom trapping",
        "cold atomic gases",
        "fundamental constants",
        "quantum information",
    ]


def test_works_summary_becomes_work_refs() -> None:
    facts = record(PIWOWAR).facts
    assert isinstance(facts, PersonFacts)
    assert facts.works is not None and len(facts.works) == WORK_GROUPS_KEPT
    assert {work.doi for work in facts.works} == {
        "10.5281/zenodo.13941457",
        "10.5281/zenodo.13941458",
        "10.5281/zenodo.4895674",
    }
    first = facts.works[0]
    assert first.title is not None
    assert first.year == 2024
    assert first.venue == "Zenodo"
    assert facts.metrics is not None
    assert facts.metrics.works_count == WORK_GROUPS_KEPT


def test_ringgold_ids_leave_the_org_name_as_the_tie() -> None:
    facts = record(PIWOWAR).facts
    assert isinstance(facts, PersonFacts)
    by_name = {a.org.name: a.org for a in facts.affiliations or []}
    assert by_name["University of Pittsburgh"].ror is None
    assert by_name["OurResearch"].ror is None


def test_grid_source_id_that_carries_a_ror_id_maps_as_ror() -> None:
    body = load(f"orcid/{PIWOWAR}.json")
    groups = body["activities-summary"]["educations"]["affiliation-group"]
    mit = next(
        group
        for group in groups
        if "Massachusetts Institute of Technology" in json.dumps(group)
    )
    for summary in mit["summaries"]:
        for value in summary.values():
            if isinstance(value, dict) and "organization" in value:
                disambiguated = value["organization"]["disambiguated-organization"]
                disambiguated["disambiguation-source"] = "GRID"
                disambiguated["disambiguated-organization-identifier"] = (
                    "https://ror.org/042nb2s44"
                )
    facts = to_record(OrcidRecord.model_validate(body), fetched_at=FETCHED_AT).facts
    assert isinstance(facts, PersonFacts)
    by_name = {a.org.name: a.org for a in facts.affiliations or []}
    assert by_name["Massachusetts Institute of Technology"].ror == "042nb2s44"


def test_minimal_record_has_no_extra_links() -> None:
    record_ = record(DE_BY)
    assert links(record_) == {f"orcid:{DE_BY}": LinkKind.SAME}
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.name == "Rolf A. de By"
    assert facts.given == "Rolf A." and facts.family == "de By"
    assert facts.keywords in (None, [])
    assert facts.other_names is None


def test_researcherid_and_affiliations_on_wang() -> None:
    record_ = record(WANG)
    assert links(record_)["researcherid:A-2233-2013"] is LinkKind.SAME
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None and len(facts.affiliations) == 9
    assert facts.country == "CN"
    relations = {a.relation for a in facts.affiliations}
    # the record carries both employments and educations
    assert relations == {"employment", "education"}


def test_scopus_only_record() -> None:
    record_ = record("0000-0003-4138-2255")
    assert links(record_) == {
        "orcid:0000-0003-4138-2255": LinkKind.SAME,
        "scopus:7005589198": LinkKind.SAME,
    }


PRIZE = "0000-0001-9888-6919"
IRAN = "0000-0002-1272-5450"


def test_activity_sections_extend_affiliations() -> None:
    facts = record(PRIZE).facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None
    relations = {a.relation for a in facts.affiliations}
    assert relations == {"employment", "education", "membership", "affiliation"}


def test_memberships_and_distinctions() -> None:
    facts = record(PRIZE).facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None
    memberships = [a for a in facts.affiliations if a.relation == "membership"]
    assert {a.org.name for a in memberships} >= {
        "American Physical Society",
        "Pontifical Academy of Sciences",
    }
    prize = next(a for a in facts.affiliations if "Nobel" in (a.role or ""))
    assert prize.relation == "affiliation"
    assert prize.org.country == "SE"
    assert prize.start is not None and prize.start.year == 1997


def test_affiliation_org_carries_country() -> None:
    facts = record(PRIZE).facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None
    assert all(a.org.country is not None for a in facts.affiliations)


def test_qualification_maps_to_education() -> None:
    # the record lists no education entries, so the education affiliation
    # comes from the qualification section
    facts = record(IRAN).facts
    assert isinstance(facts, PersonFacts)
    assert facts.affiliations is not None
    assert any(a.relation == "education" for a in facts.affiliations)
