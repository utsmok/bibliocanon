"""OpenAlex adapter tests against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bibliofabric.openalex.models import Work

from bibliocanon.adapters.work.openalex import SOURCE, TYPES, to_record
from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import License, LinkKind, OrgRef, Pid, Topic
from bibliocanon.work import (
    Location,
    LocationKind,
    OaStatus,
    WorkFacts,
    WorkRef,
    WorkType,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "openalex"
FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def record(name: str):
    work = Work.model_validate(json.loads((FIXTURES / name).read_text()))
    return to_record(work, fetched_at=FETCHED_AT)


def test_source_and_types() -> None:
    assert SOURCE == "openalex"
    assert TYPES["article"] is WorkType.ARTICLE
    assert TYPES["preprint"] is WorkType.PREPRINT
    assert TYPES["book-chapter"] is WorkType.CHAPTER
    assert TYPES["dataset"] is WorkType.DATASET
    assert "never-seen-label" not in TYPES  # unknown labels fall back to OTHER


def test_perovskite_ids_links_and_dates() -> None:
    record_ = record("s41467-019-10468-7.json")
    assert record_.source == "openalex"
    assert record_.record_id == "W2952776339"
    by_pid = {str(link.pid): link.kind for link in record_.links}
    assert by_pid["doi:10.1038/s41467-019-10468-7"] is LinkKind.SAME
    assert by_pid["pmid:31189871"] is LinkKind.SAME
    assert by_pid["pmcid:PMC6561953"] is LinkKind.SAME
    assert by_pid["mag:2952776339"] is LinkKind.SAME
    assert by_pid["openalex:W2952776339"] is LinkKind.SAME
    # OpenAlex folds the arXiv preprint into the version of record.
    assert by_pid["arxiv:1902.06646"] is LinkKind.VERSION
    facts = record_.facts
    assert facts.title == (
        "Absolute energy level positions in tin- and lead-based halide perovskites"
    )
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "article"
    assert facts.issued is None
    assert str(facts.published_online) == "2019-06-12"
    assert facts.venue is not None
    assert facts.venue.name == "Nature Communications"
    assert facts.venue.issns == ["2041-1723"]
    assert facts.venue.issn_l == "2041-1723"
    assert facts.volume == "10"
    assert facts.issue == "1"
    assert facts.pages == "2560"
    assert facts.language == "en"
    assert facts.retracted is False


def test_perovskite_authors_abstract_and_metrics() -> None:
    facts = record("s41467-019-10468-7.json").facts
    assert facts.authors is not None
    assert len(facts.authors) == 7
    assert facts.authors[0].name == "Shuxia Tao"
    assert facts.authors[0].given == "Shuxia"
    assert facts.authors[0].family == "Tao"
    assert facts.authors[0].orcid == "0000-0002-3658-8497"
    assert sum(1 for author in facts.authors if author.orcid) == 7
    assert facts.authors[0].affiliations == [
        OrgRef(name="Eindhoven University of Technology", ror="02c2kyt77", country="NL")
    ]
    assert facts.abstract is not None
    assert facts.abstract.startswith("Metal halide perovskites are promising")
    assert facts.licenses is not None
    assert facts.licenses[0].raw == "cc-by"
    assert facts.licenses[0].family == "cc-by"
    metrics = facts.metrics
    assert metrics is not None
    assert metrics.cited_by_count == 905
    assert metrics.references_count == 89
    assert metrics.oa_status == "gold"
    assert metrics.fwci == pytest.approx(23.9592)
    assert metrics.citation_percentile == pytest.approx(0.99865425)
    assert metrics.cited_by_count_by_year == {
        2026: 159,
        2025: 164,
        2024: 162,
        2023: 135,
        2022: 99,
        2021: 89,
        2020: 88,
        2019: 7,
        2018: 1,
    }
    assert facts.is_oa is True
    assert facts.oa_status is OaStatus.GOLD


def _schemes(facts: WorkFacts) -> dict[tuple[str, str], Topic]:
    topics = facts.topics
    assert topics is not None
    return {(topic.scheme or "", topic.name): topic for topic in topics}


def test_perovskite_keywords_and_topics() -> None:
    facts = record("s41467-019-10468-7.json").facts

    keywords = facts.keywords
    assert keywords is not None
    assert len(keywords) == 12
    assert keywords[0] == "halide perovskites"
    assert keywords[-1] == "perovskite optoelectronics"

    topics = _schemes(facts)
    primary = topics[("openalex-topic", "Perovskite Materials and Applications")]
    assert primary.id == "T10247"
    assert primary.score == pytest.approx(0.9990000128746033)
    assert topics[
        ("openalex-subfield", "Electrical and Electronic Engineering")
    ].id == ("2208")
    assert topics[("openalex-field", "Engineering")].id == "22"
    assert topics[("openalex-domain", "Physical Sciences")].id == "3"
    concept = topics[("openalex-concept", "Halide")]
    assert concept.id == "C171560689"
    assert concept.score == pytest.approx(0.8210999965667725)
    assert not [key for key in topics if key[0] in ("mesh", "sdg")]


def test_adma_mesh_and_sdg_topics() -> None:
    facts = record("adma.201806590.json").facts
    topics = _schemes(facts)
    mesh = topics[("mesh", "Glioblastoma")]
    assert mesh.id == "D005909"
    sdg = topics[("sdg", "Good health and well-being")]
    assert sdg.id == "3"
    assert sdg.score == pytest.approx(0.9391000270843506)


def test_locations_carry_host_kind_and_flags() -> None:
    facts = record("s41467-019-10468-7.json").facts
    locations = facts.locations
    assert locations is not None
    assert len(locations) == 15

    by_url = {location.url: location for location in locations}
    primary = by_url["https://www.nature.com/articles/s41467-019-10468-7.pdf"]
    assert primary == Location(
        url="https://www.nature.com/articles/s41467-019-10468-7.pdf",
        pdf=True,
        kind=LocationKind.PUBLISHER,
        host="Nature Communications",
        host_id=Pid.of("issnl", "2041-1723"),
        host_org=OrgRef(name="Springer Nature"),
        version="published",
        license=License(raw="cc-by", family="cc-by"),
        is_oa=True,
        primary=True,
        best_oa=True,
    )
    landing = by_url["https://doi.org/10.1038/s41467-019-10468-7"]
    assert landing.primary is True
    assert landing.pdf is False

    repository = by_url["https://pmc.ncbi.nlm.nih.gov/articles/PMC6561953/"]
    assert repository.kind is LocationKind.REPOSITORY
    assert repository.host == "PubMed Central"
    assert repository.host_id == Pid.of("openalex", "S2764455111")
    assert repository.host_org == OrgRef(name="National Institutes of Health")
    assert repository.primary is None

    arxiv = by_url["https://arxiv.org/pdf/1902.06646"]
    assert arxiv.kind is LocationKind.REPOSITORY
    assert arxiv.version == "submitted"


def test_peerj_multi_source_locations() -> None:
    facts = record("peerj.4375.json").facts
    assert facts.is_oa is True
    assert facts.oa_status is OaStatus.GOLD
    assert facts.metrics is not None
    assert facts.metrics.cited_by_count == 1838
    assert facts.metrics.references_count == 42
    locations = facts.locations
    assert locations is not None
    assert len(locations) == 14
    kinds = {location.kind for location in locations}
    assert kinds == {LocationKind.PUBLISHER, LocationKind.REPOSITORY, None}
    repositories = [
        location for location in locations if location.kind is LocationKind.REPOSITORY
    ]
    assert {location.host for location in repositories} >= {
        "PubMed Central",
        "HAL",
        "Summit (Simon Fraser University)",
    }
    pdfs = [location.url for location in locations if location.pdf]
    assert "https://pmc.ncbi.nlm.nih.gov/articles/PMC5815332/pdf/" in pdfs


def test_licenses_union_over_all_locations() -> None:
    # The primary location carries no license; a repository copy is cc-by.
    facts = record("adma.201806590.json").facts
    licenses = facts.licenses
    assert licenses is not None
    assert [license.raw for license in licenses] == ["other-oa"]
    peerj = record("peerj.4375.json").facts
    assert [license.family for license in peerj.licenses] == ["cc-by"]


def test_references_are_openalex_identified() -> None:
    facts = record("adma.201806590.json").facts
    references = facts.references
    assert references is not None
    assert len(references) == 33
    assert references[0] == WorkRef(ids=[Pid(scheme="openalex", value="W1980485314")])
    assert facts.cited_by is None
    assert facts.retraction_notice is None


def test_related_works_become_links() -> None:
    record_ = record("peerj.4375.json")
    related = [link for link in record_.links if link.kind is LinkKind.RELATED]
    assert {str(link.pid) for link in related} == {
        "openalex:W2980172586",
        "openalex:W2745347329",
        "openalex:W7098458325",
        "openalex:W2089123513",
        "openalex:W6911180224",
        "openalex:W2947429641",
        "openalex:W4321102419",
        "openalex:W1944943415",
        "openalex:W6950559171",
    }
    assert all(link.relation == "related_works" for link in related)
    # The work's own OpenAlex id stays a ``same`` link.
    own = Pid(scheme="openalex", value="W2741809807")
    assert next(link for link in record_.links if link.pid == own).kind is LinkKind.SAME


def test_title_falls_back_to_display_name() -> None:
    payload = json.loads((FIXTURES / "adma.201806590.json").read_text())
    payload["title"] = None
    facts = to_record(Work.model_validate(payload), fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    # The fallback is the record's display_name, whose casing differs from
    # the title the earlier tests assert on.
    assert facts.title == (
        "3D‐Bioprinted Mini‐Brain: A Glioblastoma Model to Study "
        "Cellular Interactions and Therapeutics"
    )


def test_adma_funding() -> None:
    facts = record("adma.201806590.json").facts
    funding = facts.funding
    assert funding is not None
    assert len(funding) == 2
    kwf = funding[0]
    assert kwf.funder_name == "KWF Kankerbestrijding"
    assert [str(pid) for pid in kwf.funder_ids] == ["ror:0368jnd28"]
    assert kwf.award == "15204"
    stw = funding[1]
    assert stw.funder_name == "Stichting voor de Technische Wetenschappen"
    assert [str(pid) for pid in stw.funder_ids] == ["ror:057tq3593"]
    assert stw.award == "15204"
    # Same award under two funders stays two entries.
    assert {entry.funder_name for entry in funding} == {
        "KWF Kankerbestrijding",
        "Stichting voor de Technische Wetenschappen",
    }
    assert facts.metrics is not None
    assert facts.metrics.cited_by_count == 362
    assert facts.metrics.oa_status == "bronze"


def _with_source(source: dict) -> WorkFacts:
    payload = json.loads((FIXTURES / "adma.201806590.json").read_text())
    payload["primary_location"]["source"] |= source
    facts = to_record(Work.model_validate(payload), fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    return facts


def test_publisher_is_the_lineage_root() -> None:
    assert record("adma.201806590.json").facts.publisher == "Wiley"
    imprint = _with_source(
        {
            "host_organization": "https://openalex.org/P4310315673",
            "host_organization_lineage": [
                "https://openalex.org/P4310315673",
                "https://openalex.org/P4310320990",
            ],
            "host_organization_lineage_names": ["Cell Press", "Elsevier BV"],
        }
    )
    assert imprint.publisher == "Elsevier BV"
    repository = _with_source(
        {
            "type": "repository",
            "host_organization": "https://openalex.org/I94624287",
            "host_organization_lineage": ["https://openalex.org/I94624287"],
            "host_organization_lineage_names": ["University of Twente"],
        }
    )
    assert repository.publisher is None


@pytest.mark.parametrize(
    ("name", "record_id"),
    [
        ("s41467-019-10468-7.json", "W2952776339"),
        ("adma.201806590.json", "W2911923471"),
    ],
)
def test_record_ids(name: str, record_id: str) -> None:
    assert record(name).record_id == record_id


def test_funders_survive_empty_awards() -> None:
    payload = json.loads((FIXTURES / "adma.201806590.json").read_text())
    payload["awards"] = []
    facts = to_record(Work.model_validate(payload), fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    funding = facts.funding
    assert funding is not None
    assert [entry.award for entry in funding] == [None, None]
    assert {str(entry.funder_ids[0]) for entry in funding} == {
        "ror:0368jnd28",
        "ror:057tq3593",
    }


def test_repository_venue_keeps_issns_but_not_the_name() -> None:
    # arXiv is a repository with an ISSN; it is where the copy sits, not
    # where the work was published, so the venue keeps no repository name.
    facts = _with_source({"type": "repository", "issn": ["2331-8422"]})
    venue = facts.venue
    assert venue is not None
    assert venue.name is None
    assert venue.issns == ["2331-8422"]


@pytest.mark.parametrize(
    "name",
    ["s41467-019-10468-7.json", "adma.201806590.json", "peerj.4375.json"],
)
def test_article_type_only_implies_research(name: str) -> None:
    facts = record(name).facts
    assert facts.article_kind is ArticleKind.RESEARCH
    assert facts.article_kind_approximate is True


@pytest.mark.parametrize(
    ("work_type", "kind", "approximate"),
    [
        ("review", ArticleKind.REVIEW, False),
        ("editorial", ArticleKind.EDITORIAL, False),
        ("letter", ArticleKind.LETTER, False),
        ("erratum", ArticleKind.CORRECTION, False),
        ("retraction", ArticleKind.CORRECTION, False),
        ("preprint", ArticleKind.RESEARCH, True),
        ("proceedings-article", ArticleKind.RESEARCH, True),
        ("book-chapter", None, None),
        ("peer-review", None, None),
        ("other", None, None),
    ],
)
def test_work_types_that_state_or_skip_a_role(work_type, kind, approximate) -> None:
    payload = json.loads((FIXTURES / "adma.201806590.json").read_text())
    payload["type"] = work_type
    facts = to_record(Work.model_validate(payload), fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.article_kind is kind
    assert facts.article_kind_approximate is approximate


def test_paratext_type_sets_the_flag_and_no_kind() -> None:
    payload = json.loads((FIXTURES / "adma.201806590.json").read_text())
    payload["type"] = "paratext"
    facts = to_record(Work.model_validate(payload), fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.is_paratext is True
    assert facts.article_kind is None
    assert facts.article_kind_approximate is None
    # The fixture's own type leaves the flag unset.
    assert record("adma.201806590.json").facts.is_paratext is None
