"""SKG-IF 1.1.0 conformance tests across all five entity kinds (BC-67)."""

from __future__ import annotations

from bibliocanon import (
    SKG_IF_CONTEXT,
    Affiliation,
    Amount,
    License,
    Location,
    Organization,
    OrgRef,
    OrgType,
    PartialDate,
    Person,
    PersonRef,
    Pid,
    Project,
    Venue,
    VenueType,
    Work,
    WorkType,
    to_skg_if,
)

EXPECTED_CONTEXT = "https://w3id.org/skg-if/context/1.1.0/skg-if.json"


def test_skg_if_context_is_pinned_to_1_1_0() -> None:
    assert SKG_IF_CONTEXT == EXPECTED_CONTEXT


def test_skg_if_all_five_entity_kinds() -> None:
    work = Work(
        canonical_id="urn:biblio:work:doi:10.1000/skg",
        identifiers=[Pid(scheme="doi", value="10.1000/skg")],
        title="Open Graphs",
        subtitle="An Overview",
        abstract="Summary text.",
        type=WorkType.SOFTWARE,
        issued=PartialDate(year=2025, month=6, day=1),
        authors=[
            PersonRef(
                name="Ana Silva",
                given="Ana",
                family="Silva",
                orcid="0000-0002-1825-0097",
                affiliations=[OrgRef(name="University of Twente", ror="006hf6230")],
            )
        ],
        locations=[
            Location(
                url="https://example.org/software",
                version="published",
                license=License(raw="https://spdx.org/licenses/MIT.html", spdx="MIT"),
            )
        ],
    )
    person = Person(
        canonical_id="urn:biblio:person:orcid:0000-0002-1825-0097",
        identifiers=[Pid(scheme="orcid", value="0000-0002-1825-0097")],
        name="Ana Silva",
        given="Ana",
        family="Silva",
        other_names=["A. Silva"],
        country="NL",
        urls=["https://example.org/ana"],
        affiliations=[
            Affiliation(
                org=OrgRef(name="University of Twente", ror="006hf6230"),
                start=PartialDate(year=2020, month=1),
                end=PartialDate(year=2025, month=12),
            )
        ],
    )
    org = Organization(
        canonical_id="urn:biblio:organization:ror:006hf6230",
        identifiers=[Pid(scheme="ror", value="006hf6230")],
        name="University of Twente",
        acronyms=["UT", "UTwente"],
        other_names=["Universiteit Twente"],
        types=[OrgType.EDUCATION, OrgType.OTHER],
        website="https://www.utwente.nl/",
        country="NL",
    )
    venue = Venue(
        canonical_id="urn:biblio:venue:issnl:0028-0836",
        identifiers=[Pid(scheme="issnl", value="0028-0836")],
        name="Nature",
        abbreviated_name="Nat.",
        other_names=["Nature Journal"],
        type=VenueType.JOURNAL,
        open_access=True,
    )
    closed_venue = Venue(
        canonical_id="urn:biblio:venue:issnl:0036-8075",
        identifiers=[Pid(scheme="issnl", value="0036-8075")],
        name="Science",
        type=VenueType.JOURNAL,
        open_access=False,
    )
    project = Project(
        canonical_id="urn:biblio:project:award:EC/856619",
        identifiers=[Pid(scheme="award", value="EC/856619")],
        title="Solar Twins",
        abstract="Twinning project.",
        code="856619",
        acronym="SolarTwins",
        funder=OrgRef(name="European Commission", ror="00k4n6c32"),
        programme="H2020-WIDESPREAD-2018-03",
        amount=Amount(value=799446.0, currency="EUR"),
        start=PartialDate(year=2020, month=1, day=1),
        end=PartialDate(year=2023, month=6, day=30),
        keywords=["solar"],
        url="https://cordis.europa.eu/project/id/856619",
        participants=[OrgRef(name="University of Twente", ror="006hf6230")],
    )

    doc = to_skg_if([work, person, org, venue, closed_venue, project])
    assert doc["@context"] == EXPECTED_CONTEXT
    graph = doc["@graph"]
    assert len(graph) == 6

    product, skg_person, skg_org, skg_venue, skg_closed, skg_grant = graph

    # product
    assert product["entity_type"] == "product"
    assert product["local_identifier"] == work.canonical_id
    assert product["product_type"] == "research software"
    assert product["titles"] == {"none": ["Open Graphs", "An Overview"]}
    assert product["abstracts"] == {"none": ["Summary text."]}
    assert product["dates"] == {"publication": ["2025-06-01"]}
    assert product["contributions"] == [
        {
            "by": "urn:biblio:person:orcid:0000-0002-1825-0097",
            "rank": 1,
            "role": "author",
            "declared_affiliations": ["urn:biblio:organisation:ror:006hf6230"],
        }
    ]
    assert product["manifestations"] == [
        {
            "identifiers": [{"scheme": "url", "value": "https://example.org/software"}],
            "version": "published",
            "licence": "https://spdx.org/licenses/MIT.html",
        }
    ]

    # person
    assert skg_person["entity_type"] == "person"
    assert skg_person["local_identifier"] == person.canonical_id
    assert skg_person["name"] == "Ana Silva"
    assert skg_person["given_name"] == "Ana"
    assert skg_person["family_name"] == "Silva"
    assert skg_person["affiliations"] == [
        {
            "affiliation": "urn:biblio:organisation:ror:006hf6230",
            "period": {"start": "2020-01", "end": "2025-12"},
        }
    ]

    # organisation
    assert skg_org["entity_type"] == "organisation"
    assert skg_org["local_identifier"] == org.canonical_id
    assert skg_org["name"] == "University of Twente"
    assert skg_org["short_name"] == "UT"
    assert skg_org["other_names"] == ["Universiteit Twente", "UTwente"]
    assert skg_org["types"] == ["education", "unspecified"]
    assert skg_org["country"] == "NL"
    assert skg_org["website"] == "https://www.utwente.nl/"

    # venue
    assert skg_venue["entity_type"] == "venue"
    assert skg_venue["local_identifier"] == venue.canonical_id
    assert skg_venue["name"] == "Nature"
    assert skg_venue["acronym"] == "Nat."
    assert skg_venue["type"] == "journal"
    assert skg_venue["access_rights"] == {"status": "open"}
    assert skg_closed["access_rights"] == {"status": "closed"}

    # grant
    assert skg_grant["entity_type"] == "grant"
    assert skg_grant["local_identifier"] == project.canonical_id
    assert skg_grant["titles"] == {"none": ["Solar Twins"]}
    assert skg_grant["abstracts"] == {"none": ["Twinning project."]}
    assert skg_grant["grant_number"] == "856619"
    assert skg_grant["acronym"] == "SolarTwins"
    assert skg_grant["funding_agency"] == "urn:biblio:organisation:ror:00k4n6c32"
    assert skg_grant["funding_stream"] == "H2020-WIDESPREAD-2018-03"
    assert skg_grant["currency"] == "EUR"
    assert skg_grant["funded_amount"] == 799446.0
    assert skg_grant["duration"] == {"start": "2020-01-01", "end": "2023-06-30"}
    assert skg_grant["keywords"] == ["solar"]
    assert skg_grant["website"] == "https://cordis.europa.eu/project/id/856619"
    assert skg_grant["beneficiaries"] == ["urn:biblio:organisation:ror:006hf6230"]
