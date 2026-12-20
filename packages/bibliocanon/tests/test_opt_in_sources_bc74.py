"""Tests for all 13 BC-74 opt-in sources and adapters."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from bibliofabric.dblp.models import AuthorRef, Publication as DblpPublication
from bibliofabric.gleif.models import Address, Entity, LeiRecord, Name
from bibliofabric.icite.models.publication import Publication as ICitePublication
from bibliofabric.jct.models import AgreementSheetRow
from bibliofabric.jufo.models.channel import Channel, ChannelHit
from bibliofabric.lobidgnd.models import GndResource, SameAsEntry
from bibliofabric.pubmed.models.article import (
    Article,
    MedlineCitation,
    PubmedArticle,
)
from bibliofabric.re3data.models import (
    LocalizedName,
    Repository,
    RepositoryIdentifiers,
)
from bibliofabric.rxiv.models import Preprint
from bibliofabric.semanticscholar.models import Paper as S2Paper
from bibliofabric.viaf.models import ViafCluster, ViafData, ViafMainHeadings
from bibliofabric.zenodo.models import ZenodoRecord, ZenodoRecordMetadata

from bibliocanon.adapters.organization.opt_in import gleif_organization
from bibliocanon.adapters.person.opt_in import lobidgnd_person, viaf_person
from bibliocanon.adapters.venue.opt_in import (
    jct_venue,
    jufo_venue,
    openapc_venue,
    re3data_venue,
)
from bibliocanon.adapters.work.opt_in import (
    dblp_work,
    icite_work,
    pubmed_work,
    rxiv_work,
    semanticscholar_work,
    zenodo_work,
)
from bibliocanon.model import EntityKind
from bibliocanon.organization import OrganizationFacts
from bibliocanon.person import PersonFacts
from bibliocanon.sources import SOURCES, specs_for
from bibliocanon.venue import VenueFacts, VenueType
from bibliocanon.vocab import country_of
from bibliocanon.work import WorkFacts, WorkType

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def test_all_13_sources_registered_as_opt_in() -> None:
    expected = {
        EntityKind.VENUE: {"jufo", "jct", "openapc", "re3data"},
        EntityKind.WORK: {
            "pubmed",
            "icite",
            "rxiv",
            "dblp",
            "zenodo",
            "semanticscholar",
        },
        EntityKind.PERSON: {"viaf", "lobidgnd"},
        EntityKind.ORGANIZATION: {"gleif"},
    }
    for kind, names in expected.items():
        known = SOURCES[kind]
        defaults = {spec.name for spec in specs_for(kind)}
        for name in names:
            assert name in known, f"{name} missing from SOURCES[{kind}]"
            assert known[name].default is False, f"{name} must be opt-in"
            assert name not in defaults


def test_batch_a_venue_and_repo_adapters() -> None:
    jufo = jufo_venue(
        Channel(
            jufo_id="123",
            name="Nature",
            issnl="0028-0836",
            issn_print="0028-0836",
            issn_online="1476-4687",
            publisher="Nature Portfolio",
            type="Journal",
            country="United Kingdom",
            language="eng",
        ),
        fetched_at=NOW,
    )
    assert isinstance(jufo.facts, VenueFacts)
    assert jufo.source == "jufo"
    assert jufo.facts.issn_l == "0028-0836"
    assert jufo.facts.type is VenueType.JOURNAL
    assert jufo.facts.languages == ["en"]
    assert jufo.facts.country == "GB"

    hit = jufo_venue(
        ChannelHit(
            jufo_id="123", name="Nature", link="https://jufo.fi/123", type="Journal"
        ),
        fetched_at=NOW,
    )
    assert isinstance(hit.facts, VenueFacts)
    assert hit.facts.name == "Nature"
    assert hit.facts.homepage is None  # the link is JUFO's own page

    jct = jct_venue(
        AgreementSheetRow.model_validate(
            {
                "Journal Name": "European Journal",
                "ISSN (print)": "1234-5679",
                "ISSN (online)": "1234-5679",
            }
        ),
        fetched_at=NOW,
    )
    assert isinstance(jct.facts, VenueFacts)
    assert jct.source == "jct"
    assert jct.facts.name == "European Journal"

    apc = openapc_venue(
        {
            "doi": "10.1000/apc",
            "issn_l": "1433-8351",
            "issn": "1433-8351",
            "publisher": "Springer",
            "journal_full_title": "Test Journal",
            "euro": "1490.50",
        },
        fetched_at=NOW,
    )
    assert isinstance(apc.facts, VenueFacts)
    assert apc.source == "openapc"
    assert apc.facts.apc is not None
    assert apc.facts.apc.value == 1490.5
    assert apc.facts.apc.currency == "EUR"
    assert apc.facts.has_apc is True

    repo = re3data_venue(
        Repository(
            identifiers=RepositoryIdentifiers(re3data="r3d100010001"),
            repository_name=LocalizedName(name="4TU.ResearchData", language="eng"),
            repository_url="https://data.4tu.nl",
            keywords=["engineering"],
        ),
        fetched_at=NOW,
    )
    assert isinstance(repo.facts, VenueFacts)
    assert repo.source == "re3data"
    assert repo.facts.type is VenueType.REPOSITORY
    assert any(link.pid.scheme == "re3data" for link in repo.links)


def test_batch_b_work_adapters() -> None:
    pm = pubmed_work(
        PubmedArticle(
            medline_citation=MedlineCitation(
                pmid="12345678",
                article=Article(title="Biomedical Metadata"),
            )
        ),
        fetched_at=NOW,
    )
    assert isinstance(pm.facts, WorkFacts)
    assert pm.source == "pubmed"
    assert pm.facts.title == "Biomedical Metadata"
    assert any(
        link.pid.scheme == "pmid" and link.pid.value == "12345678" for link in pm.links
    )

    ic = icite_work(
        ICitePublication(
            pmid=12345678,
            doi="10.1000/icite",
            title="Citation Impact",
            year=2024,
            journal="BMC Medicine",
            citation_count=42,
        ),
        fetched_at=NOW,
    )
    assert isinstance(ic.facts, WorkFacts)
    assert ic.source == "icite"
    assert ic.facts.metrics is not None
    assert ic.facts.metrics.cited_by_count == 42

    rx = rxiv_work(
        Preprint(
            doi="10.1101/2026.01.01.123456",
            title="A Fresh Preprint",
            authors="Alice Smith; Bob Jones",
            date="2026-01-01",
            license="cc_by",
            server="biorxiv",
            published="10.1000/published",
        ),
        fetched_at=NOW,
    )
    assert isinstance(rx.facts, WorkFacts)
    assert rx.facts.type is WorkType.PREPRINT
    assert rx.facts.authors is not None
    assert len(rx.facts.authors) == 2

    db = dblp_work(
        DblpPublication(
            key="journals/cacm/Codd70",
            title="A Relational Model of Data",
            authors=[AuthorRef(name="Edgar F. Codd")],
            year="1970",
            venue="Commun. ACM",
            doi="10.1145/362384.362685",
            access="open",
        ),
        fetched_at=NOW,
    )
    assert isinstance(db.facts, WorkFacts)
    assert db.source == "dblp"
    assert db.facts.is_oa is True

    ze = zenodo_work(
        ZenodoRecord(
            id=999,
            doi="10.5281/zenodo.999",
            title="Open Dataset",
            metadata=ZenodoRecordMetadata(
                title="Open Dataset",
                access_right="open",
                publication_date="2026-12-01",
                keywords=["open data"],
            ),
        ),
        fetched_at=NOW,
    )
    assert isinstance(ze.facts, WorkFacts)
    assert ze.source == "zenodo"
    assert ze.facts.is_oa is True
    assert ze.facts.keywords == ["open data"]

    s2 = semanticscholar_work(
        S2Paper(
            paper_id="abcdef123456",
            title="Semantic Linking",
            year=2025,
            external_ids={"DOI": "10.1000/s2", "PubMed": "87654321"},
            citation_count=10,
            reference_count=20,
            is_open_access=True,
        ),
        fetched_at=NOW,
    )
    assert isinstance(s2.facts, WorkFacts)
    assert s2.source == "semanticscholar"
    assert {link.pid.scheme for link in s2.links} >= {"s2", "doi", "pmid"}


def test_batch_c_person_and_org_adapters() -> None:
    viaf = viaf_person(
        ViafCluster(
            viaf_id="1234567",
            main_headings=ViafMainHeadings(data=[ViafData(text="Ada Lovelace")]),
        ),
        fetched_at=NOW,
    )
    assert isinstance(viaf.facts, PersonFacts)
    assert viaf.source == "viaf"
    assert viaf.facts.name == "Ada Lovelace"
    assert any(link.pid.scheme == "viaf" for link in viaf.links)

    gnd = lobidgnd_person(
        GndResource(
            gnd_identifier="118574639",
            preferred_name="Ada Lovelace",
            variant_name=["Augusta Ada King"],
            same_as=[SameAsEntry(id="https://orcid.org/0000-0001-2345-6789")],
        ),
        fetched_at=NOW,
    )
    assert isinstance(gnd.facts, PersonFacts)
    assert gnd.source == "lobidgnd"
    assert {link.pid.scheme for link in gnd.links} == {"gnd", "orcid"}

    gleif = gleif_organization(
        LeiRecord(
            id="5493001KJTIIGC8Y1R12",
            lei="5493001KJTIIGC8Y1R12",
            entity=Entity(
                legal_name=Name(name="Example Foundation"),
                legal_address=Address(country="NL"),
            ),
        ),
        fetched_at=NOW,
    )
    assert isinstance(gleif.facts, OrganizationFacts)
    assert gleif.source == "gleif"
    assert gleif.facts.name == "Example Foundation"
    assert gleif.facts.country == "NL"
    assert any(link.pid.scheme == "lei" for link in gleif.links)


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("UNITED STATES", "US"),
        ("Netherlands", "NL"),
        ("KOREA, REPUBLIC OF", "KR"),
        ("REPUBLIC OF CHINA", "TW"),
        ("RUSSIAN FEDERATION", "RU"),
        ("nl", "NL"),
        # DOAJ prints the ISO 3166 names, with "and" and a straight apostrophe.
        ("Trinidad and Tobago", "TT"),
        ("Côte d'Ivoire", "CI"),
        ("Brunei Darussalam", "BN"),
        ("Iran, Islamic Republic of", "IR"),
        ("INTERNATIONAL", None),
        ("", None),
        (None, None),
    ],
)
def test_country_of_maps_jufo_country_names(raw: str | None, code: str | None) -> None:
    assert country_of(raw) == code
