"""Unit tests for the Retraction Watch adapter and opt-in source (BC-69)."""

from __future__ import annotations

from datetime import UTC, datetime

from bibliofabric.crossref.retraction_watch import (
    RetractionWatchRecord,
    group_retractions_by_doi,
)

from bibliocanon import EntityKind, Pid
from bibliocanon.adapters.work import retraction_watch
from bibliocanon.sources import SOURCES
from bibliocanon.sources.work import retraction_watch_source
from bibliocanon.work import WorkFacts

FETCHED_AT = datetime(2026, 12, 19, tzinfo=UTC)


def _row(**overrides) -> RetractionWatchRecord:
    defaults = {
        "record_id": "12345",
        "original_paper_doi": "10.1000/original",
        "retraction_doi": "10.1000/notice",
        "retraction_nature": "Retraction",
    }
    defaults.update(overrides)
    return RetractionWatchRecord(**defaults)


def test_to_record_converts_retraction_and_filters_other_natures() -> None:
    record = retraction_watch.to_record(_row(), fetched_at=FETCHED_AT, response_id=7)
    assert record is not None
    assert record.source == "retraction_watch"
    assert record.record_id == "12345"
    assert record.response_id == 7
    assert record.same_pids() == [Pid(scheme="doi", value="10.1000/original")]
    assert isinstance(record.facts, WorkFacts)
    assert record.facts.retracted is True
    assert record.facts.retraction_notice == "10.1000/notice"

    # Case-insensitive and whitespace-trimmed match.
    assert (
        retraction_watch.to_record(
            _row(retraction_nature="  retraction "), fetched_at=FETCHED_AT
        )
        is not None
    )

    # Non-retraction notices are ignored.
    for nature in ("Expression of concern", "Correction", "Reinstatement", None, ""):
        assert (
            retraction_watch.to_record(
                _row(retraction_nature=nature), fetched_at=FETCHED_AT
            )
            is None
        )


def test_to_record_drops_unavailable_and_invalid_dois() -> None:
    assert (
        retraction_watch.to_record(
            _row(original_paper_doi="unavailable"), fetched_at=FETCHED_AT
        )
        is None
    )
    assert (
        retraction_watch.to_record(
            _row(original_paper_doi="not-a-doi"), fetched_at=FETCHED_AT
        )
        is None
    )

    record = retraction_watch.to_record(
        _row(retraction_doi="unavailable"), fetched_at=FETCHED_AT
    )
    assert record is not None
    assert isinstance(record.facts, WorkFacts)
    assert record.facts.retracted is True
    assert record.facts.retraction_notice is None


def test_retraction_watch_records_and_opt_in_source() -> None:
    rows = [
        _row(record_id="1", original_paper_doi="10.1000/retracted"),
        _row(
            record_id="2",
            original_paper_doi="10.1000/eoc",
            retraction_nature="Expression of concern",
        ),
        _row(record_id="3", original_paper_doi="unavailable"),
    ]
    index = group_retractions_by_doi(rows)

    all_records = retraction_watch.retraction_watch_records(
        index, fetched_at=FETCHED_AT
    )
    assert [record.record_id for record in all_records] == ["1"]

    filtered = retraction_watch.retraction_watch_records(
        index,
        pids=[Pid(scheme="doi", value="10.1000/other")],
        fetched_at=FETCHED_AT,
    )
    assert filtered == []

    # Never registered as a live default source.
    assert "retraction_watch" not in SOURCES[EntityKind.WORK]
    spec = retraction_watch_source(index)
    assert spec.default is False
    assert spec.name == "retraction_watch"


async def test_retraction_watch_source_fetch_and_adapt() -> None:
    index = group_retractions_by_doi(
        [
            _row(record_id="10", original_paper_doi="10.1000/retracted"),
            _row(
                record_id="11",
                original_paper_doi="10.1000/retracted",
                retraction_nature="Correction",
            ),
        ]
    )
    spec = retraction_watch_source(index)
    pid = Pid(scheme="doi", value="10.1000/retracted")
    fetched = await spec.fetch(None, [pid], 5.0)
    assert list(fetched.found) == [pid]
    assert len(fetched.found[pid]) == 1
    adapted = spec.to_record(fetched.found[pid][0], fetched_at=FETCHED_AT)
    assert adapted.record_id == "10"
