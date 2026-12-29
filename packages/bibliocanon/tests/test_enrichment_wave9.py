"""Tests for OpenAlex reference_lines / opt-in /text (BC-72) and OLS terms (BC-71)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from bibliofabric.ols.models.term import OlsTerm
from bibliofabric.openalex.models.work import ReferenceLine

from bibliocanon.adapters.work.openalex import (
    classify_text_aboutness,
    enrich_references_from_lines,
)
from bibliocanon.model import Pid, Topic
from bibliocanon.ontology import resolve_topics_ols
from bibliocanon.work import WorkRef


class _FakeWorks:
    def __init__(self, lines: list[ReferenceLine]) -> None:
        self._lines = lines
        self.called: list[str] = []

    async def reference_lines(self, work_id: str) -> list[ReferenceLine]:
        self.called.append(work_id)
        return self._lines


class _FakeOpenAlexClient:
    def __init__(self, lines: list[ReferenceLine], text_result: object = None) -> None:
        self.works = _FakeWorks(lines)
        self._text_result = text_result
        self.text_calls: list[tuple[str, str | None]] = []

    async def text(self, title: str, abstract: str | None = None) -> object:
        self.text_calls.append((title, abstract))
        return self._text_result


class _FakeOlsClient:
    def __init__(self, terms_by_query: dict[tuple[str, str], list[OlsTerm]]) -> None:
        self._terms = terms_by_query
        self.calls: list[tuple[str, str | None]] = []

    async def select(
        self, q: str, *, ontology: str | None = None, rows: int | None = None
    ) -> list[OlsTerm]:
        self.calls.append((q, ontology))
        return self._terms.get((ontology or "", q.casefold()), [])


async def test_enrich_references_from_lines_fills_existing_and_appends() -> None:
    lines = [
        ReferenceLine(
            work_id="https://openalex.org/W100",
            raw_doi="https://doi.org/10.1000/xyz",
            raw_reference_string="Smith, J. (2021). Open Science Infrastructure. Nature.",
        ),
        ReferenceLine(
            work_id="https://openalex.org/W200",
            raw_doi="10.2000/abc",
            raw_reference_string="Doe, A. (2019). Bibliometrics at Scale.",
        ),
    ]
    client = _FakeOpenAlexClient(lines)
    existing = [WorkRef(ids=[Pid(scheme="openalex", value="W100")])]

    enriched = await enrich_references_from_lines(client, "W999", existing)

    # Original input is not mutated.
    assert existing[0].doi is None
    assert client.works.called == ["W999"]
    assert len(enriched) == 2

    first = enriched[0]
    assert first.doi == "10.1000/xyz"
    assert first.year == 2021
    assert first.title == "Open Science Infrastructure"
    assert first.raw == "Smith, J. (2021). Open Science Infrastructure. Nature."

    second = enriched[1]
    assert second.doi == "10.2000/abc"
    assert second.year == 2019
    assert second.title == "Bibliometrics at Scale"
    assert second.ids == [Pid(scheme="openalex", value="W200")]


@pytest.mark.parametrize(
    ("line", "year", "title"),
    [
        # A Nature-style line from the references of W2159974629.
        (
            "Lucchetta, E., Lee, J., Fu, L., Patel, N. & Ismagilov, R. Dynamics of"
            " Drosophila embryonic patterning network perturbed in space and time"
            " using microfluidics. Nature 434, 1134–1138 (2005)",
            2005,
            "Dynamics of Drosophila embryonic patterning network perturbed in space"
            " and time using microfluidics",
        ),
        # "et al." ends the author block; it is not the title.
        (
            "Majumdar, A. et al. Scanning thermal microscopy. Nature 140, 136 (2010)",
            2010,
            "Scanning thermal microscopy",
        ),
        # The line carries no title, and a journal abbreviation is not one.
        (
            "Edgar, R. S., and Wood, W. B., Proc. US Nat. Acad. Sci., 55, 498 (1966).",
            1966,
            None,
        ),
        ("W12345", None, None),
    ],
)
async def test_enrich_references_reads_year_and_title_of_a_line(
    line: str, year: int | None, title: str | None
) -> None:
    [ref] = await enrich_references_from_lines(
        _FakeOpenAlexClient([ReferenceLine(raw_reference_string=line)]), "W999"
    )
    assert (ref.year, ref.title) == (year, title)


async def test_classify_text_aboutness_requires_opt_in() -> None:
    client = _FakeOpenAlexClient([])
    with pytest.raises(ValueError, match="opt_in=True"):
        await classify_text_aboutness(client, "Some Title")
    assert client.text_calls == []


async def test_classify_text_aboutness_maps_topics_when_opted_in() -> None:
    topic = SimpleNamespace(
        id="https://openalex.org/T1",
        display_name="Open Science",
        score=0.9,
        subfield=SimpleNamespace(id="https://openalex.org/SF1", display_name="Policy"),
        field=SimpleNamespace(id="https://openalex.org/F1", display_name="Social"),
        domain=None,
    )
    concept = SimpleNamespace(
        id="https://openalex.org/C1",
        display_name="Metadata",
        score=0.8,
    )
    fake_result = SimpleNamespace(
        topics=[topic], primary_topic=topic, concepts=[concept]
    )
    client = _FakeOpenAlexClient([], text_result=fake_result)

    topics = await classify_text_aboutness(client, "Open metadata", opt_in=True)

    assert client.text_calls == [("Open metadata", None)]
    assert {(t.scheme, t.name, t.id) for t in topics} == {
        ("openalex-topic", "Open Science", "T1"),
        ("openalex-subfield", "Policy", "SF1"),
        ("openalex-field", "Social", "F1"),
        ("openalex-concept", "Metadata", "C1"),
    }


async def test_resolve_topics_ols_deduplicates_and_matches_exact_label() -> None:
    client = _FakeOlsClient(
        {
            (
                "mesh",
                "bibliometrics",
            ): [
                OlsTerm(
                    iri="http://id.nlm.nih.gov/mesh/D015706",
                    label="Bibliometrics",
                    obo_id="MESH:D015706",
                    ontology_name="mesh",
                    short_form="D015706",
                ),
                OlsTerm(
                    iri="http://id.nlm.nih.gov/mesh/D999999",
                    label="Bibliometrics Extended",
                    ontology_name="mesh",
                ),
            ]
        }
    )
    topics = [
        Topic(name="Bibliometrics", scheme="mesh"),
        Topic(name="bibliometrics", scheme="mesh"),
        Topic(name="Open Science", scheme="openalex-topic"),
    ]

    resolved = await resolve_topics_ols(topics, client=client)

    assert client.calls == [("Bibliometrics", "mesh")]
    assert len(resolved) == 2
    assert resolved[0].iri == "http://id.nlm.nih.gov/mesh/D015706"
    assert resolved[0].label == "Bibliometrics"
    assert resolved[0].obo_id == "MESH:D015706"
    assert resolved[1].topic_name == "bibliometrics"


async def test_resolve_topics_ols_rejects_bad_concurrency() -> None:
    with pytest.raises(ValueError, match="concurrency"):
        await resolve_topics_ols([], concurrency=0)
