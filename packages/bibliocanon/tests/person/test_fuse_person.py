"""Fusion of person records from several sources for one ORCID iD."""

from bibliofabric.orcid.models import OrcidRecord

from bibliocanon.adapters.person.openaire import to_record as openaire_to_record
from bibliocanon.adapters.person.openalex import to_record as openalex_to_record
from bibliocanon.adapters.person.orcid import to_record as orcid_to_record
from bibliocanon.adapters.person.wikidata import to_record as wikidata_to_record
from bibliocanon.discrepancies import discrepancies
from bibliocanon.fusion import fuse
from bibliocanon.model import ConflictLevel, PartialDate
from bibliocanon.person import Person, PersonFacts
from bibliocanon.record import SourceRecord

from .conftest import (
    FETCHED_AT,
    MAO,
    SCHUBERTH,
    WANG,
    ZAIDAN,
    load,
    openaire_person,
    openalex_authors,
    orcid_record,
    wikidata_persons,
    wikidata_persons_of_rows,
)


def wang_records() -> list[SourceRecord]:
    """One ORCID record, two OpenAlex profiles of the known split, one OpenAIRE."""
    authors = openalex_authors(WANG)
    return [
        orcid_to_record(orcid_record(WANG), fetched_at=FETCHED_AT),
        openalex_to_record(authors[0], fetched_at=FETCHED_AT),
        openalex_to_record(
            next(a for a in authors if (a.id or "").endswith("A5006478489")),
            fetched_at=FETCHED_AT,
        ),
        openaire_to_record(openaire_person(WANG), fetched_at=FETCHED_AT),
    ]


def person() -> Person:
    [fused] = fuse(wang_records())
    assert isinstance(fused, Person)
    return fused


def test_one_cluster_per_orcid() -> None:
    entity = person()
    assert entity.canonical_id == f"urn:biblio:person:orcid:{WANG}"
    assert entity.records == {
        "orcid": [WANG],
        "openalex": ["A5100779393", "A5006478489"],
        "openaire": [WANG],
    }
    schemes = {pid.scheme for pid in entity.identifiers}
    assert schemes == {"orcid", "openalex", "researcherid"}
    assert entity.pid("orcid") == WANG
    assert entity.pid("researcherid") == "A-2233-2013"


def test_name_provenance() -> None:
    entity = person()
    name = entity.provenance["name"]
    assert name.chosen == ["orcid"]
    # authority keeps one value per source; the profiles both normalize to the
    # same label text, so no source dissents here
    assert set(name.values) == {"orcid", "openalex", "openaire"}
    assert name.conflict is ConflictLevel.NONE


def test_name_discrepancy_across_sources() -> None:
    """OpenAIRE writes "Mao Kai", OpenAlex "Kai Mao": a minor label conflict."""
    authors = openalex_authors(MAO)
    records = [
        openalex_to_record(authors[0], fetched_at=FETCHED_AT),
        openaire_to_record(openaire_person(MAO), fetched_at=FETCHED_AT),
    ]
    [entity] = fuse(records)
    assert isinstance(entity, Person)
    assert entity.canonical_id == f"urn:biblio:person:orcid:{MAO}"
    name = entity.provenance["name"]
    assert name.chosen == ["openaire"]
    assert name.conflict is ConflictLevel.MINOR
    assert name.dissent == ["openalex"]
    assert name.values == {"openaire": "Mao Kai", "openalex": "Kai Mao"}
    found = discrepancies([entity], include_minor=True)
    discrepancy = next(d for d in found if d.field == "name")
    assert discrepancy.chosen == ["openaire"]
    assert discrepancy.dissent == ["openalex"]
    assert discrepancy.fix_at["openalex"].who
    # without minor disagreements the label difference is not reported
    assert not any(d.field == "name" for d in discrepancies([entity]))


def test_affiliations_of_one_org_and_relation_merge() -> None:
    orcid = orcid_to_record(orcid_record(SCHUBERTH), fetched_at=FETCHED_AT)
    # Schuberth lists three distinct ORCID employments at Twente: a bare
    # current row, an associate professorship, and an assistant
    # professorship. Distinct same-source tenures stay separate entries.
    [orcid_only] = fuse([orcid])
    assert isinstance(orcid_only, Person)
    twente = [
        affiliation
        for affiliation in orcid_only.affiliations or []
        if affiliation.org.name == "University of Twente"
        and affiliation.relation == "employment"
    ]
    assert len(twente) == 3
    assert {affiliation.role for affiliation in twente} == {
        None,
        "Associate Professor",
        "Assistant Professor",
    }
    other = openalex_to_record(openalex_authors(SCHUBERTH)[0], fetched_at=FETCHED_AT)
    [fused] = fuse([orcid, other])
    assert isinstance(fused, Person)
    # OpenAlex's generic "affiliation" for Twente (years 2016 to 2026) joins
    # the first employment entry: its dates fill in, the relation stays.
    merged = [
        affiliation
        for affiliation in fused.affiliations or []
        if affiliation.org.name == "University of Twente"
        and affiliation.relation == "employment"
    ]
    assert len(merged) == 3
    assert merged[0].sources == ["orcid", "openalex"]
    assert merged[0].role is None
    assert merged[0].start == PartialDate(year=2016)
    assert merged[0].end == PartialDate(year=2026)
    assert merged[1].sources == ["orcid"]


def test_name_only_tie_joins_the_same_org_with_a_ror_id() -> None:
    orcid = orcid_to_record(orcid_record(SCHUBERTH), fetched_at=FETCHED_AT)
    wikidata = wikidata_to_record(
        wikidata_persons()["Q87722142"], fetched_at=FETCHED_AT
    )
    [fused] = fuse([orcid, wikidata])
    assert isinstance(fused, Person)
    employment = [
        affiliation
        for affiliation in fused.affiliations or []
        if affiliation.org.name == "University of Twente"
        and affiliation.relation == "employment"
    ]
    # Three ORCID tenures stay separate; the Wikidata employer tie (P108)
    # joins the first and its ROR id fills the name-only current row.
    assert len(employment) == 3
    assert employment[0].sources == ["orcid", "wikidata"]
    assert employment[0].org.ror == "006hf6230"
    assert employment[1].sources == ["orcid"]
    # The Wikidata item also names the doctoral employer with a ROR id the
    # ORCID record lacks (RINGGOLD only), and it fills that entry too.
    wuerzburg = [
        affiliation
        for affiliation in fused.affiliations or []
        if "Würzburg" in (affiliation.org.name or "")
        and affiliation.relation == "employment"
    ]
    # ORCID writes the German name without a ROR id; Wikidata's English name
    # carries one. Different names keep the entries apart (union).
    assert len(wuerzburg) == 2
    by_source = {affiliation.sources[0]: affiliation for affiliation in wuerzburg}
    assert by_source["wikidata"].org.ror == "00fbnyb24"
    assert by_source["orcid"].org.ror is None


def test_orcid_credit_name_is_the_display_name() -> None:
    payload = load(f"orcid/{WANG}.json")
    payload["person"]["name"]["credit-name"]["value"] = "C.-X. Wang"
    record = orcid_to_record(OrcidRecord.model_validate(payload), fetched_at=FETCHED_AT)
    facts = record.facts
    assert isinstance(facts, PersonFacts)
    assert facts.name == "C.-X. Wang"
    assert facts.given == "Cheng-Xiang"


def test_part_of_external_ids_are_not_same_links() -> None:
    payload = load(f"orcid/{WANG}.json")
    externals = payload["person"]["external-identifiers"]["external-identifier"]
    externals[0]["external-id-relationship"] = "part-of"
    record = orcid_to_record(OrcidRecord.model_validate(payload), fetched_at=FETCHED_AT)
    schemes = {link.pid.scheme for link in record.links}
    assert "researcherid" not in schemes


def test_affiliation_views_differ_per_source() -> None:
    entity = person()
    entry = entity.provenance["affiliations"]
    assert entry.strategy.value == "union"
    assert set(entry.values) == {"orcid", "openalex"}
    # ORCID employments and the OpenAlex profiles name different sets; union
    # keeps every view with its source
    orcid_view, openalex_view = entry.values["orcid"], entry.values["openalex"]
    assert {item["org"]["name"] for item in orcid_view} != {
        item["org"]["name"] for item in openalex_view
    }
    assert any("Heriot-Watt" in item["org"]["name"] for item in orcid_view)
    assert any("Purple Mountain" in item["org"]["name"] for item in openalex_view)
    # union fields carry no conflict level: the disagreement shows in the
    # per-source values above, not in discrepancies()
    assert not any(
        d.field == "affiliations" for d in discrepancies([entity], include_minor=True)
    )


def test_observed_orcids_are_facts_not_links() -> None:
    entity = person()
    assert entity.observed_orcids is not None
    assert WANG not in entity.observed_orcids
    assert len(entity.observed_orcids) == 12
    assert all(pid.scheme != "orcid" or pid.value == WANG for pid in entity.identifiers)


def test_metrics_stay_per_source() -> None:
    entity = person()
    assert set(entity.metrics) == {"orcid", "openalex"}
    assert entity.metrics["orcid"].works_count == 3
    assert entity.metrics["openalex"].works_count == 846


def test_crosswalk_identifiers_reach_the_canonical_record() -> None:
    records = [
        openaire_to_record(openaire_person(ZAIDAN), fetched_at=FETCHED_AT),
        wikidata_to_record(wikidata_persons()["Q57413388"], fetched_at=FETCHED_AT),
    ]
    [entity] = fuse(records)
    assert isinstance(entity, Person)
    assert entity.pid("wikidata") == "Q57413388"
    assert entity.pid("scopus") == "56462752500"
    assert entity.pid("researcherid") == "S-1290-2019"


def test_identity_conflict_on_two_same_orcids() -> None:
    """An item that carries a second ORCID iD is reported, not joined.

    Wikidata items can carry two P496 statements after an upstream merge;
    the adapter maps both, clustering refuses to join them with the ORCID
    record, and the conflict names the records involved.
    """
    rows = load("wikidata/orcids.json")["results"]["bindings"]
    extra = {
        "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q87722142"},
        "orcid": {"type": "literal", "value": WANG},
        "itemLabel": {"type": "literal", "value": "Florian Schuberth"},
    }
    grouped: dict[str, list[dict]] = {}
    for row in [*rows, extra]:
        grouped.setdefault(row["item"]["value"], []).append(row)
    record = wikidata_to_record(
        wikidata_persons_of_rows([*rows, extra])["Q87722142"],
        fetched_at=FETCHED_AT,
    )
    fused = fuse(
        [orcid_to_record(orcid_record(SCHUBERTH), fetched_at=FETCHED_AT), record]
    )
    conflicts = [c for entity in fused for c in entity.identity_conflicts]
    assert conflicts
    assert conflicts[0].scheme == "orcid"
    assert set(conflicts[0].values) == {SCHUBERTH, WANG}
    assert "wikidata:Q87722142" in conflicts[0].records
