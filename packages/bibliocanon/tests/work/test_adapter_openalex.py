"""OpenAlex adapter tests against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bibliocanon.adapters.work.openalex import SOURCE, TYPES, to_record
from bibliocanon.model import LinkKind, OrgRef
from bibliocanon.work import Location, WorkType
from bibliofabric.openalex.models import Work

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
        OrgRef(name="Eindhoven University of Technology", ror="02c2kyt77")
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


def test_perovskite_subjects_and_locations() -> None:
    facts = record("s41467-019-10468-7.json").facts

    subjects = facts.subjects
    assert subjects is not None
    assert len(subjects) == 12
    assert subjects[0] == "halide perovskites"
    assert subjects[-1] == "perovskite optoelectronics"

    locations = facts.locations
    assert locations is not None
    assert len(locations) == 15
    assert locations[0] == Location(
        url="https://www.nature.com/articles/s41467-019-10468-7.pdf",
        pdf=True,
        host="Nature Communications",
        version="published",
    )
    assert locations[1] == Location(
        url="https://doi.org/10.1038/s41467-019-10468-7",
        host="Nature Communications",
        version="published",
    )
    assert (
        Location(
            url="https://arxiv.org/pdf/1902.06646",
            pdf=True,
            host="arXiv",
            version="submitted",
        )
        in locations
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


@pytest.mark.parametrize(
    ("name", "record_id"),
    [
        ("s41467-019-10468-7.json", "W2952776339"),
        ("adma.201806590.json", "W2911923471"),
    ],
)
def test_record_ids(name: str, record_id: str) -> None:
    assert record(name).record_id == record_id
