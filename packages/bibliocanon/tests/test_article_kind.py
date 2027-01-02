"""The role of a work: the shared label lookup, fusion, paratext, and stored rows."""

import json
import sqlite3
from datetime import UTC, datetime

from bibliofabric.crossref.retraction_watch import RetractionWatchRecord

from bibliocanon import (
    ConflictLevel,
    EntityKind,
    FusionPolicy,
    Link,
    LinkKind,
    Pid,
    SourceRecord,
    Store,
    Work,
    WorkFacts,
    fuse,
)
from bibliocanon.adapters.work import retraction_watch
from bibliocanon.article_kind import ArticleKind, kind_from_label

DOI = "doi:10.1000/quantum.2024"
FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def test_label_lookup_ignores_case_and_punctuation() -> None:
    assert kind_from_label("Journal Article") is ArticleKind.RESEARCH
    assert kind_from_label("INFO:EU-REPO/SEMANTICS/ARTICLE") is ArticleKind.RESEARCH
    assert (
        kind_from_label("http://purl.org/coar/resource_type/c_dcae04bc")
        is ArticleKind.REVIEW
    )
    # A label outside the table names no kind.
    assert kind_from_label("Experimental survey data") is None
    assert kind_from_label(None) is None


def test_a_declared_kind_beats_an_inferred_one_without_dissent(make_record):
    # Crossref files a review as a journal-article; Europe PMC names the review.
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                article_kind=ArticleKind.RESEARCH,
                article_kind_approximate=True,
            ),
            make_record(
                "europepmc",
                "e",
                same=[DOI],
                article_kind=ArticleKind.REVIEW,
                article_kind_approximate=False,
            ),
        ]
    )
    assert isinstance(work, Work)
    assert work.article_kind is ArticleKind.REVIEW
    assert work.article_kind_approximate is False
    entry = work.provenance["article_kind"]
    assert entry.chosen == ["europepmc"]
    assert entry.values == {"crossref": "research", "europepmc": "review"}
    assert entry.conflict is ConflictLevel.NONE
    assert entry.dissent == []
    flag = work.provenance["article_kind_approximate"]
    assert flag.chosen == ["europepmc"]
    assert flag.values == {"crossref": True, "europepmc": False}


def test_two_declared_kinds_that_differ_conflict(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                article_kind=ArticleKind.LETTER,
                article_kind_approximate=False,
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                article_kind=ArticleKind.EDITORIAL,
                article_kind_approximate=False,
            ),
        ],
        FusionPolicy(kinds={EntityKind.WORK: ("openalex", "crossref")}),
    )
    assert isinstance(work, Work)
    # The first declared kind in the field order stays, with the other as dissent.
    assert work.article_kind is ArticleKind.EDITORIAL
    entry = work.provenance["article_kind"]
    assert entry.chosen == ["openalex"]
    assert entry.conflict is ConflictLevel.CONFLICT
    assert entry.dissent == ["crossref"]


def test_letter_against_comment_is_minor(make_record):
    (work,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                article_kind=ArticleKind.LETTER,
                article_kind_approximate=False,
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                article_kind=ArticleKind.COMMENT,
                article_kind_approximate=False,
            ),
        ]
    )
    assert isinstance(work, Work)
    entry = work.provenance["article_kind"]
    assert entry.conflict is ConflictLevel.MINOR
    assert entry.dissent == ["openalex"]


def test_approximate_flag_follows_the_chosen_record(make_record):
    (inferred,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                article_kind=ArticleKind.RESEARCH,
                article_kind_approximate=True,
            ),
            make_record(
                "openalex",
                "W1",
                same=[DOI],
                article_kind=ArticleKind.RESEARCH,
                article_kind_approximate=True,
            ),
        ]
    )
    assert isinstance(inferred, Work)
    assert inferred.article_kind is ArticleKind.RESEARCH
    assert inferred.article_kind_approximate is True
    assert inferred.provenance["article_kind_approximate"].chosen == ["crossref"]

    # A declared kind that ranks later still wins, and its flag comes along.
    (declared,) = fuse(
        [
            make_record(
                "crossref",
                "c",
                same=[DOI],
                article_kind=ArticleKind.RESEARCH,
                article_kind_approximate=True,
            ),
            make_record(
                "europepmc",
                "e",
                same=[DOI],
                article_kind=ArticleKind.CASE_REPORT,
                article_kind_approximate=False,
            ),
        ]
    )
    assert isinstance(declared, Work)
    assert declared.article_kind is ArticleKind.CASE_REPORT
    assert declared.article_kind_approximate is False


def test_paratext_sets_the_flag_and_carries_no_kind(make_record):
    (work,) = fuse(
        [
            make_record("crossref", "c", same=[DOI], title="Cover"),
            make_record("openalex", "W1", same=[DOI], is_paratext=True),
        ]
    )
    assert isinstance(work, Work)
    assert work.is_paratext is True
    assert work.article_kind is None
    assert work.article_kind_approximate is None
    assert work.provenance["is_paratext"].chosen == ["openalex"]


def test_a_retraction_row_states_no_role() -> None:
    record = retraction_watch.to_record(
        RetractionWatchRecord(
            record_id="12345",
            original_paper_doi="10.1000/original",
            retraction_doi="10.1000/notice",
            retraction_nature="Retraction",
        ),
        fetched_at=FETCHED_AT,
    )
    assert record is not None
    facts = record.facts
    assert isinstance(facts, WorkFacts)
    assert facts.retracted is True
    assert facts.article_kind is None


def _stored_record() -> SourceRecord:
    return SourceRecord(
        source="crossref",
        record_id="c",
        fetched_at=FETCHED_AT,
        links=[
            Link(
                kind=LinkKind.SAME, pid=Pid(scheme="doi", value="10.1000/quantum.2024")
            )
        ],
        facts=WorkFacts(
            title="Quantum Membranes Revisited",
            article_kind=ArticleKind.RESEARCH,
            article_kind_approximate=True,
        ),
    )


def test_rows_stored_without_the_kind_fields_still_load(tmp_path):
    path = tmp_path / "legacy.sqlite"
    with Store(path) as store:
        store.add_records([_stored_record()])

    # Cut the row back to what a store wrote before the kind fields existed.
    db = sqlite3.connect(path)
    (row,) = db.execute("SELECT rowid, facts FROM records").fetchall()
    facts = {
        key: value
        for key, value in json.loads(row[1]).items()
        if key not in {"article_kind", "article_kind_approximate", "is_paratext"}
    }
    db.execute(
        "UPDATE records SET facts = ? WHERE rowid = ?", (json.dumps(facts), row[0])
    )
    db.commit()
    db.close()

    with Store(path) as store:
        (loaded,) = store.records()
        (work,) = store.fuse()
    assert isinstance(loaded.facts, WorkFacts)
    assert loaded.facts.article_kind is None
    assert loaded.facts.article_kind_approximate is None
    assert loaded.facts.is_paratext is None
    assert isinstance(work, Work)
    assert work.title == "Quantum Membranes Revisited"
    assert work.article_kind is None
