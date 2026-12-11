"""ORCID adapter tests against captured /record responses."""

from bibliocanon.adapters.person.orcid import SOURCE, to_record
from bibliocanon.model import LinkKind
from bibliocanon.person import PersonFacts

from .conftest import DE_BY, FETCHED_AT, SCHUBERTH, WANG, orcid_record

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
