"""Tests for Wave 10 offline QA tools: BC-78 trust, BC-77 benchmarks, BC-76 dedup."""

from __future__ import annotations

import json
from pathlib import Path

from bibliocanon.benchmarks import (
    BENCHMARK_LICENSES,
    BenchmarkPair,
    score_affiliation_benchmark,
    score_person_benchmark,
)
from bibliocanon.dedup import DedupRow, find_duplicate_candidates
from bibliocanon.discrepancies import Agreement
from bibliocanon.model import DuplicateCandidate, EntityKind
from bibliocanon.qa_cli import main
from bibliocanon.trust import compute_trust_report, format_trust_report


def test_duplicate_candidate_optional_probability() -> None:
    plain = DuplicateCandidate(canonical_id="urn:biblio:work:doi:10.1/a", rule="title")
    assert plain.probability is None
    scored = DuplicateCandidate(
        canonical_id="urn:biblio:work:doi:10.1/b",
        rule="splink-duckdb",
        probability=0.92,
    )
    assert scored.probability == 0.92


def test_trust_report_ranks_reliable_source_first() -> None:
    agreements = [
        Agreement(
            kind=EntityKind.VENUE,
            field="publisher",
            left="crossref",
            right="doaj",
            compared=10,
            agreed=9,
            conflicted=1,
        ),
        Agreement(
            kind=EntityKind.VENUE,
            field="publisher",
            left="crossref",
            right="oai",
            compared=10,
            agreed=2,
            conflicted=8,
        ),
        Agreement(
            kind=EntityKind.VENUE,
            field="publisher",
            left="doaj",
            right="oai",
            compared=10,
            agreed=2,
            conflicted=8,
        ),
    ]
    report = compute_trust_report(agreements)
    assert report.iterations >= 1
    order = report.suggested_orders["venue.publisher"]
    assert order[-1] == "oai"
    md = format_trust_report(report)
    assert "venue.publisher" in md
    assert "manually" in md


def test_benchmark_licenses_and_scoring() -> None:
    assert BENCHMARK_LICENSES["affrodb"].spdx_or_id == "CC0-1.0"
    assert BENCHMARK_LICENSES["s2and"].spdx_or_id == "ODC-BY"
    assert BENCHMARK_LICENSES["affrodb"].commercial_ok is True
    assert BENCHMARK_LICENSES["s2and"].commercial_ok is True

    pairs = [
        BenchmarkPair(left="Wei-Ming Chen", right="Weiming Chen", is_match=True),
        BenchmarkPair(left="Wei Wang", right="Wu Wang", is_match=False),
        BenchmarkPair(
            left="Nurul Aina binti Ahmad", right="Nurul Aina Ahmad", is_match=True
        ),
    ]
    score = score_person_benchmark("sample", pairs)
    assert score.tp == 2
    assert score.tn == 1
    assert score.fp == 0
    assert score.fn == 0
    assert score.f1 == 1.0

    aff_score = score_affiliation_benchmark(
        "aff",
        [BenchmarkPair(left="UT", right="UT", is_match=True)],
        lambda a, b: a.lower() == b.lower(),
    )
    assert aff_score.total == 1
    assert aff_score.precision == 1.0


def test_find_duplicate_candidates_blocking() -> None:
    rows = [
        DedupRow(
            canonical_id="urn:biblio:work:doi:10.1/a",
            title="Open Science Living Lab",
            year=2026,
            first_author="Samuel Mok",
        ),
        DedupRow(
            canonical_id="urn:biblio:work:doi:10.1/b",
            title="Open Science Living Lab!",
            year=2026,
            first_author="Samuel Mok",
        ),
        DedupRow(
            canonical_id="urn:biblio:work:doi:10.1/c",
            title="Unrelated Work",
            year=2025,
            first_author="Ada Lovelace",
        ),
    ]
    found = find_duplicate_candidates(rows)
    assert len(found) == 1
    left_id, cand = found[0]
    assert left_id == "urn:biblio:work:doi:10.1/a"
    assert cand.canonical_id == "urn:biblio:work:doi:10.1/b"
    assert cand.rule == "title+year+first_author"
    assert cand.probability == 0.95


def test_qa_cli_subcommands(tmp_path: Path, capsys) -> None:
    agr_path = tmp_path / "agreements.json"
    agr_path.write_text(
        json.dumps(
            [
                {
                    "kind": "venue",
                    "field": "name",
                    "left": "doaj",
                    "right": "issn",
                    "compared": 5,
                    "agreed": 5,
                }
            ]
        ),
        encoding="utf-8",
    )
    assert main(["trust-report", str(agr_path), "--format", "json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["suggested_orders"]["venue.name"] == ["doaj", "issn"]

    assert main(["benchmark", "--list-licenses"]) == 0
    lics = json.loads(capsys.readouterr().out)
    assert "affrodb" in lics and "s2and" in lics

    rows_path = tmp_path / "rows.jsonl"
    rows_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "canonical_id": "a",
                        "title": "Hello World",
                        "year": 2025,
                        "first_author": "Ada",
                    }
                ),
                json.dumps(
                    {
                        "canonical_id": "b",
                        "title": "Hello World",
                        "year": 2025,
                        "first_author": "Ada",
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )
    assert main(["dedup-candidates", "--jsonl", str(rows_path)]) == 0
    dups = json.loads(capsys.readouterr().out)
    assert len(dups) == 1
    assert dups[0]["candidate"]["probability"] == 0.95
