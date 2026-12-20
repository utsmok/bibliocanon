"""Offline QA CLI for Wave 10 tools: trust report, benchmarks, and dedup."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from .benchmarks import BENCHMARK_LICENSES, load_jsonl_pairs, score_person_benchmark
from .dedup import DedupRow, find_duplicate_candidates, load_rows_via_duckdb
from .discrepancies import Agreement
from .trust import compute_trust_report, format_trust_report


def _cmd_trust(args: argparse.Namespace) -> int:
    raw = json.loads(Path(args.agreements).read_text(encoding="utf-8"))
    rows = [Agreement.model_validate(item) for item in raw]
    report = compute_trust_report(rows)
    if args.format == "json":
        print(report.model_dump_json(indent=2))
    else:
        print(format_trust_report(report), end="")
    return 0


def _cmd_benchmark(args: argparse.Namespace) -> int:
    if args.list_licenses:
        print(
            json.dumps(
                {k: v.model_dump() for k, v in BENCHMARK_LICENSES.items()},
                indent=2,
            )
        )
        return 0
    if not args.pairs:
        raise SystemExit("--pairs is required unless --list-licenses is set")
    pairs = load_jsonl_pairs(Path(args.pairs))
    score = score_person_benchmark(args.name, pairs, include_review=not args.auto_only)
    print(score.model_dump_json(indent=2))
    return 0


def _cmd_dedup(args: argparse.Namespace) -> int:
    if args.jsonl:
        rows = [
            DedupRow.model_validate(json.loads(line))
            for line in Path(args.jsonl).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    elif args.dsn and args.query:
        rows = load_rows_via_duckdb(args.dsn, args.query, source_kind=args.source_kind)
    else:
        raise SystemExit("Provide either --jsonl or both --dsn and --query")
    candidates = find_duplicate_candidates(rows, min_probability=args.min_probability)
    payload = [
        {"canonical_id": left_id, "candidate": cand.model_dump()}
        for left_id, cand in candidates
    ]
    print(json.dumps(payload, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bibliocanon-qa")
    sub = parser.add_subparsers(dest="command", required=True)

    trust = sub.add_parser(
        "trust-report", help="Compute per-field trust report (BC-78)"
    )
    trust.add_argument("agreements", help="JSON file of Agreement rows")
    trust.add_argument("--format", choices=("markdown", "json"), default="markdown")
    trust.set_defaults(func=_cmd_trust)

    bench = sub.add_parser("benchmark", help="Score matching benchmarks (BC-77)")
    bench.add_argument("--list-licenses", action="store_true")
    bench.add_argument("--pairs", help="Path to local JSONL benchmark pairs")
    bench.add_argument("--name", default="person-benchmark")
    bench.add_argument("--auto-only", action="store_true")
    bench.set_defaults(func=_cmd_benchmark)

    dedup = sub.add_parser(
        "dedup-candidates", help="Find duplicate candidates via DuckDB (BC-76)"
    )
    dedup.add_argument("--jsonl", help="Local JSONL file of DedupRow objects")
    dedup.add_argument("--dsn", help="SQLite path or Postgres DSN for DuckDB ATTACH")
    dedup.add_argument(
        "--source-kind", choices=("sqlite", "postgres"), default="sqlite"
    )
    dedup.add_argument("--query", help="SQL query returning (id, title, year, author)")
    dedup.add_argument("--min-probability", type=float, default=0.7)
    dedup.set_defaults(func=_cmd_dedup)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


__all__ = ["build_parser", "main"]
