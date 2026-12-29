"""Ownership of a deposit: which relations make it the material of the work it names."""

import json
from pathlib import Path
from typing import Any

from bibliocanon.links import (
    OWNED_RELATIONS,
    dryad_owned_relation,
    is_supplement_document,
    owned_relation,
)

FIXTURES = Path(__file__).parent / "fixtures" / "work" / "datacite"
ARTICLE = "10.1080/01916122.2026.2753622"


def attributes(name: str) -> dict[str, Any]:
    """The ``attributes`` of the one record a captured DataCite body holds."""
    data = json.loads((FIXTURES / f"{name}.json").read_text())["data"]
    return (data[0] if isinstance(data, list) else data)["attributes"]


def related(record: dict[str, Any]) -> list[tuple[str | None, str | None]]:
    return [
        (entry.get("relationType"), entry.get("relatedIdentifier"))
        for entry in record.get("relatedIdentifiers", [])
    ]


def test_owned_relations_are_an_allowlist() -> None:
    assert sorted(OWNED_RELATIONS) == [
        "HasPart",
        "IsDescribedBy",
        "IsDocumentedBy",
        "IsPartOf",
        "IsSupplementTo",
        "IsSupplementedBy",
    ]
    for relation in sorted(OWNED_RELATIONS):
        assert owned_relation(relation) == relation
    for relation in ("IsDerivedFrom", "References", "Compiles", "", None):
        assert owned_relation(relation) is None


def test_deposit_that_derives_from_three_papers_owns_none() -> None:
    record = attributes("figshare-derived-from-three-papers")
    pairs = related(record)
    assert len(pairs) == 3
    assert {relation for relation, _ in pairs} == {"IsDerivedFrom"}
    assert all(owned_relation(relation) is None for relation, _ in pairs)
    types = record["types"]
    assert not is_supplement_document(
        types["resourceTypeGeneral"], types["resourceType"], pairs
    )


def test_journal_contribution_is_a_supplement_document() -> None:
    record = attributes("figshare-journal-contribution")
    general, specific = (
        record["types"]["resourceTypeGeneral"],
        record["types"]["resourceType"],
    )
    assert (general, specific) == ("JournalArticle", "Journal contribution")
    assert is_supplement_document(general, specific, related(record))
    # The same label without IsSupplementTo is the manuscript itself.
    assert not is_supplement_document(general, specific, [])
    # A copy of the article is not its supplement.
    assert not is_supplement_document(
        general,
        specific,
        [("IsSupplementTo", ARTICLE), ("IsVersionOf", f"https://doi.org/{ARTICLE}")],
    )
    # A Zenodo paper typed JournalArticle with the same relation is an article.
    assert not is_supplement_document("JournalArticle", "", related(record))


def dryad_works(doi: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURES / "dryad-related-works.json").read_text())[doi][
        "relatedWorks"
    ]


def test_dryad_dataset_names_its_paper_through_primary_article() -> None:
    works = dryad_works("10.5061/dryad.w6m905r2r")
    assert dryad_owned_relation(works, "10.1139/cjfas-2025-0141") == "primary_article"
    # One article among several is another paper that cites the data.
    assert dryad_owned_relation(works, "10.1139/cjfas-2023-0172") is None
    assert dryad_owned_relation(works, "10.1139/cjfas-2023-0172".upper()) is None


def test_dryad_lone_article_names_the_paper() -> None:
    works = dryad_works("10.5061/dryad.djh9w0whp")
    assert (
        dryad_owned_relation(works, "https://doi.org/10.1242/JEB.252685") == "article"
    )
    assert dryad_owned_relation(works, "10.1242/jeb.2526850") is None
    assert dryad_owned_relation(works, "not a doi") is None
