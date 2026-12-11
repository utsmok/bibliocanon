"""Wikidata person adapter tests against a captured SPARQL answer."""

import pytest

from bibliocanon.adapters.person.wikidata import SOURCE, to_record
from bibliocanon.model import LinkKind, Pid
from bibliocanon.person import PersonFacts
from bibliocanon.record import SourceRecord

from .conftest import FETCHED_AT, WANG, wikidata_persons


def record(qid: str) -> SourceRecord:
    return to_record(wikidata_persons()[qid], fetched_at=FETCHED_AT)


def links(record_) -> dict[str, str]:
    return {str(link.pid): link.kind for link in record_.links}


def test_zaidan_crosswalk_and_employers() -> None:
    record_ = record("Q57413388")
    assert record_.source == SOURCE == "wikidata"
    assert record_.record_id == "Q57413388"
    found = links(record_)
    assert found["wikidata:Q57413388"] is LinkKind.SAME
    assert found["orcid:0000-0001-7813-3362"] is LinkKind.SAME
    # the Scopus id arrives on P1153 or P4012; both map to the scopus scheme
    assert found["scopus:56462752500"] is LinkKind.SAME
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.name == "Esmat Zaidan"
    assert facts.family == "Zaidan"
    employers = {a.org.name: a.org.ror for a in facts.affiliations or []}
    assert employers["Hamad Bin Khalifa University"] == "03eyq4y97"
    assert employers["Qatar University"] == "00yhnba62"
    assert "University of Waterloo" in employers
    assert {a.relation for a in facts.affiliations or []} == {"employment"}


def test_wang_full_crosswalk() -> None:
    found = links(record("Q88450523"))
    assert found["wikidata:Q88450523"] is LinkKind.SAME
    assert found["isni:0000000381667781"] is LinkKind.SAME
    assert found["viaf:1078149108661368780003"] is LinkKind.SAME
    assert found["gnd:1194705014"] is LinkKind.SAME
    assert found["scopus:9941461600"] is LinkKind.SAME
    assert found[f"orcid:{WANG}"] is LinkKind.SAME


@pytest.mark.parametrize("qid", ["Q57413388", "Q88450523"])
def test_every_link_is_shape_checked(qid: str) -> None:
    record_ = record(qid)
    for link in record_.links:
        assert link.kind is LinkKind.SAME
        assert Pid.of(link.pid.scheme, link.pid.value) == link.pid
