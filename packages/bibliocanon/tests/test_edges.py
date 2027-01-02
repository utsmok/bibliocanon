"""Citation-edge merge, version groups, and the OpenAlex id-to-DOI map.

Pure tests: no HTTP, no store. The works come from bibliocanon's own
fusion, so the grouping runs against its real output.
"""

from datetime import UTC, datetime
from typing import Any

from bibliocanon import (
    EdgeObservation,
    Link,
    LinkKind,
    PartialDate,
    Pid,
    Work,
    WorkFacts,
    doi_map,
    fuse,
    merge_edges,
    rollup_edges,
    version_groups,
)
from bibliocanon.model import ClusterLink
from bibliocanon.record import SourceRecord

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def _pid(text: str) -> Pid:
    built = Pid.of(*text.split(":", 1))
    assert built is not None
    return built


def _record(record_id: str, doi: str | None = None, **fields: Any) -> SourceRecord:
    links = [Link(kind=LinkKind.SAME, pid=Pid(scheme="doi", value=doi))] if doi else []
    return SourceRecord(
        source="openalex",
        record_id=record_id,
        fetched_at=FETCHED_AT,
        links=links,
        facts=WorkFacts.model_validate(fields),
    )


def _fused_work(**fields: Any) -> Work:
    """One fused work from one record, so links and identifiers are real."""
    [work] = fuse([_record(fields.pop("record_id"), **fields)])
    assert isinstance(work, Work)
    return work


def _linked(preprint: Work) -> None:
    preprint.links = [
        ClusterLink(kind=LinkKind.VERSION, pid=Pid(scheme="doi", value="10.1234/vor"))
    ]


def _preprint_and_vor() -> tuple[Work, Work]:
    preprint = _fused_work(
        record_id="W1",
        title="Preprint",
        doi="10.1234/preprint",
        issued=PartialDate(year=2022),
    )
    vor = _fused_work(
        record_id="W2",
        title="Published",
        doi="10.1234/vor",
        issued=PartialDate(year=2023),
    )
    _linked(preprint)
    return preprint, vor


def test_merge_edges_counts_sources_and_ranks_reference_lists() -> None:
    merged = merge_edges(
        [
            EdgeObservation("A", "B", "openalex", from_reference_list=True),
            EdgeObservation("A", "B", "opencitations", from_reference_list=False),
            EdgeObservation("A", "B", "openalex", from_reference_list=False),
            EdgeObservation("B", "C", "openalex", from_reference_list=False),
            EdgeObservation("C", "C", "openalex", from_reference_list=True),
        ]
    )
    assert [(edge.citing, edge.cited) for edge in merged] == [("A", "B"), ("B", "C")]
    ab = merged[0]
    assert ab.sources == ("openalex", "opencitations")
    assert ab.confidence == 2
    # The reference-list observation outranks the citation-list inference.
    assert ab.from_reference_list is True
    assert merged[1].from_reference_list is False


class _FakeWorksResource:
    """works.batch_get stand-in: hands back the prepared entities."""

    def __init__(self, works_by_id: dict[str, Any]) -> None:
        self._works = works_by_id
        self.calls: list[list[str]] = []

    async def batch_get(self, ids: list[str], **kwargs: Any) -> dict[str, Any]:
        # OpenAlex accepts at most 100 values in one filter.
        assert kwargs["batch_size"] <= 100
        self.calls.append(list(ids))
        return {wid: self._works[wid] for wid in ids if wid in self._works}


class _FakeOpenAlexClient:
    def __init__(self, works_by_id: dict[str, Any]) -> None:
        self.works = _FakeWorksResource(works_by_id)


class _OpenAlexWork:
    def __init__(self, doi: str | None) -> None:
        self.doi = doi


async def test_doi_map_batches_and_normalizes() -> None:
    client = _FakeOpenAlexClient(
        {
            "W1": _OpenAlexWork("https://doi.org/10.1234/Alpha"),
            "W2": _OpenAlexWork(None),
        }
    )
    out = await doi_map(client, ["W1", "https://openalex.org/W2", "W3"])
    assert out == {"W1": "10.1234/alpha", "W2": None}
    # One batched call carrying the bare normalized ids; W3 stays in the
    # call and is absent from the answer.
    assert client.works.calls == [["W1", "W2", "W3"]]


async def test_doi_map_with_no_usable_ids_is_empty() -> None:
    client = _FakeOpenAlexClient({})
    assert await doi_map(client, ["not-an-id", ""]) == {}
    assert client.works.calls == []


def test_version_groups_pick_latest_year() -> None:
    preprint, vor = _preprint_and_vor()
    groups = version_groups([preprint, vor])
    assert set(groups) == {preprint.canonical_id, vor.canonical_id}
    group = groups[preprint.canonical_id]
    # The 2023 version of record represents the group.
    assert group.primary == vor.canonical_id
    assert group.members == {preprint.canonical_id, vor.canonical_id}


def test_rollup_merges_versions_into_one_edge() -> None:
    preprint, vor = _preprint_and_vor()
    groups = version_groups([preprint, vor])
    other = _fused_work(record_id="W3", title="Other", doi="10.1234/other")
    edges = merge_edges(
        [
            EdgeObservation(
                preprint.canonical_id,
                other.canonical_id,
                "openalex",
                from_reference_list=True,
            ),
            EdgeObservation(
                vor.canonical_id,
                other.canonical_id,
                "crossref",
                from_reference_list=True,
            ),
        ]
    )
    rolled = rollup_edges(edges, groups)
    assert len(rolled) == 1
    assert (rolled[0].citing, rolled[0].cited) == (vor.canonical_id, other.canonical_id)
    assert rolled[0].sources == ("crossref", "openalex")


def test_rollup_drops_edges_inside_one_group() -> None:
    preprint, vor = _preprint_and_vor()
    groups = version_groups([preprint, vor])
    edges = merge_edges(
        [EdgeObservation(preprint.canonical_id, vor.canonical_id, "openalex")]
    )
    assert rollup_edges(edges, groups) == []
