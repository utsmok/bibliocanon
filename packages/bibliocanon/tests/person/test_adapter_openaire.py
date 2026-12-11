"""OpenAIRE person adapter tests against a captured batch response."""

from bibliofabric.openaire.models import Person

from bibliocanon.adapters.person.openaire import SOURCE, to_record
from bibliocanon.model import LinkKind, Topic
from bibliocanon.person import PersonFacts

from .conftest import FETCHED_AT, MAO, SCHUBERTH, WANG, ZAIDAN, openaire_person


def record(orcid: str):
    return to_record(openaire_person(orcid), fetched_at=FETCHED_AT)


def links(record_) -> dict[str, str]:
    return {str(link.pid): link.kind for link in record_.links}


def test_name_and_scopus() -> None:
    record_ = record(MAO)
    assert record_.source == SOURCE == "openaire"
    # the record id is the ORCID, the key the source looks the person up by
    assert record_.record_id == MAO
    found = links(record_)
    assert found[f"orcid:{MAO}"] is LinkKind.SAME
    assert found["scopus:57205420289"] is LinkKind.SAME
    # OpenAIRE carries the name in "Mao Kai" order; fusion keeps it as a label
    assert record_.facts.name == "Mao Kai"
    assert record_.facts.given == "Mao" and record_.facts.family == "Kai"


def test_pid_varieties_map_or_stay_out() -> None:
    found = links(record(ZAIDAN))
    assert found["scopus:56462752500"] is LinkKind.SAME
    assert found["researcherid:S-1290-2019"] is LinkKind.SAME
    # Loop profile and SciProfiles have no pid scheme; the ORCID pid is the
    # record's own link, never a second one
    assert not any("1328940" in pid or "1494192" in pid for pid in found)
    assert len(found) == 3


def test_researcher_id_variant_type() -> None:
    # 9729-9592 carries the pid type "Researcher ID", with a space
    found = links(record(WANG))
    assert found["researcherid:A-2233-2013"] is LinkKind.SAME
    assert found[f"orcid:{WANG}"] is LinkKind.SAME


def test_schuberth_and_facts() -> None:
    record_ = record(SCHUBERTH)
    assert links(record_) == {
        f"orcid:{SCHUBERTH}": LinkKind.SAME,
        "researcherid:B-4606-2017": LinkKind.SAME,
        "scopus:57190884819": LinkKind.SAME,
    }
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.name == "Florian Schuberth"
    assert facts.metrics is None
    assert facts.affiliations is None


def test_subjects_split_by_scheme() -> None:
    # the Graph API no longer serves subjects on person records; this pins
    # the mapping with a model-level payload
    payload = {
        "id": "openaire____::58f4b2c1",
        "originalId": [SCHUBERTH],
        "givenName": "Florian",
        "familyName": "Schuberth",
        "subject": [
            {"value": "Photonics", "schema": "fos"},
            {"value": "Educational assessment", "schema": "keyword"},
            {"value": "SDG 4", "schema": "sdg"},
        ],
    }
    person = Person.model_validate(payload)
    record_ = to_record(person, fetched_at=FETCHED_AT)
    assert record_.record_id == SCHUBERTH
    facts = record_.facts
    assert isinstance(facts, PersonFacts)
    assert facts.keywords == ["Educational assessment"]
    assert facts.topics == [
        Topic(name="Photonics", scheme="fos"),
        Topic(name="SDG 4", scheme="sdg"),
    ]
