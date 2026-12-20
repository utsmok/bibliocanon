"""Offline DuckDB-backed duplicate-candidate finder (BC-76).

Reads records from SQLite (via DuckDB's ``sqlite`` extension) or PostgreSQL
(via DuckDB's ``postgres`` extension) without adding SQLite tables. Optional
Splink scoring uses the ``splink`` package on its DuckDB backend when
installed; otherwise callers can run the lightweight deterministic DuckDB
blocking rule pass.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from .model import DuplicateCandidate
from .vocab import text_key


class DedupRow(BaseModel):
    """Minimal record shape consumed by offline duplicate detection."""

    model_config = ConfigDict(frozen=True)

    canonical_id: str
    title: str | None = None
    year: int | None = None
    first_author: str | None = None


def find_duplicate_candidates(
    rows: Iterable[DedupRow],
    *,
    min_probability: float = 0.7,
) -> list[tuple[str, DuplicateCandidate]]:
    """Find likely duplicate pairs using normalized DuckDB-style blocking keys.

    Produces :class:`DuplicateCandidate` entries carrying an explicit
    ``probability`` in ``[0, 1]`` for curator review; never merges clusters.
    """
    items = list(rows)
    by_title_year: dict[tuple[str, int | None], list[DedupRow]] = {}
    for row in items:
        tkey = text_key(row.title)
        if not tkey:
            continue
        by_title_year.setdefault((tkey, row.year), []).append(row)

    found: list[tuple[str, DuplicateCandidate]] = []
    seen: set[tuple[str, str]] = set()
    for bucket in by_title_year.values():
        if len(bucket) < 2:  # noqa: PLR2004
            continue
        for idx, left in enumerate(bucket):
            for right in bucket[idx + 1 :]:
                pair_key = (
                    (left.canonical_id, right.canonical_id)
                    if left.canonical_id <= right.canonical_id
                    else (right.canonical_id, left.canonical_id)
                )
                if pair_key[0] == pair_key[1] or pair_key in seen:
                    continue
                seen.add(pair_key)
                left_author = text_key(left.first_author)
                right_author = text_key(right.first_author)
                if left_author and right_author and left_author == right_author:
                    rule = "title+year+first_author"
                    prob = 0.95
                elif left.year is not None and left.year == right.year:
                    rule = "title+year"
                    prob = 0.80
                else:
                    rule = "title"
                    prob = 0.65
                if prob >= min_probability:
                    found.append(
                        (
                            pair_key[0],
                            DuplicateCandidate(
                                canonical_id=pair_key[1],
                                rule=rule,
                                probability=prob,
                            ),
                        )
                    )
    return sorted(found, key=lambda pair: (pair[0], pair[1].canonical_id))


def run_splink_duckdb(
    rows: Sequence[DedupRow],
    *,
    threshold_match_probability: float = 0.7,
) -> list[tuple[str, DuplicateCandidate]]:
    """Run Splink probabilistic linkage on DuckDB if ``splink`` is installed."""
    try:
        duckdb = importlib.import_module("duckdb")
        cl = importlib.import_module("splink.comparison_library")
        splink = importlib.import_module("splink")
    except ImportError as exc:
        msg = (
            "Optional dependencies 'duckdb' and 'splink' are required for "
            "run_splink_duckdb(); install them or use find_duplicate_candidates()."
        )
        raise ImportError(msg) from exc

    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE records (unique_id VARCHAR, title VARCHAR, year INTEGER, first_author VARCHAR)"
    )
    con.executemany(
        "INSERT INTO records VALUES (?, ?, ?, ?)",
        [(r.canonical_id, r.title or "", r.year, r.first_author or "") for r in rows],
    )
    settings: dict[str, Any] = {
        "link_type": "dedupe_only",
        "comparisons": [
            cl.JaroWinklerAtThresholds("title", [0.9, 0.8]),
            cl.ExactMatch("year"),
            cl.JaroWinklerAtThresholds("first_author", [0.9]),
        ],
        "blocking_rules_to_generate_predictions": [
            splink.block_on("year"),
            splink.block_on("first_author"),
        ],
    }
    linker = splink.Linker("records", settings, splink.DuckDBAPI(connection=con))
    predictions = linker.predict(
        threshold_match_probability=threshold_match_probability
    )
    df = predictions.as_pandas_dataframe()
    out: list[tuple[str, DuplicateCandidate]] = []
    for record in df.to_dict(orient="records"):
        left_id = str(record["unique_id_l"])
        right_id = str(record["unique_id_r"])
        prob = max(0.0, min(1.0, float(record["match_probability"])))
        out.append(
            (
                left_id,
                DuplicateCandidate(
                    canonical_id=right_id,
                    rule="splink-duckdb",
                    probability=round(prob, 4),
                ),
            )
        )
    return out


def load_rows_via_duckdb(
    source_dsn: str,
    query: str,
    *,
    source_kind: str = "sqlite",
) -> list[DedupRow]:
    """Read ``DedupRow`` rows from SQLite or Postgres via DuckDB."""
    try:
        import duckdb  # noqa: PLC0415
    except ImportError as exc:
        msg = "Optional dependency 'duckdb' is required to attach SQLite or Postgres."
        raise ImportError(msg) from exc

    con = duckdb.connect(":memory:")
    if source_kind == "postgres":
        con.execute("INSTALL postgres; LOAD postgres;")
        con.execute(f"ATTACH '{source_dsn}' AS src (TYPE POSTGRES, READ_ONLY);")
    elif source_kind == "sqlite":
        con.execute("INSTALL sqlite; LOAD sqlite;")
        con.execute(f"ATTACH '{source_dsn}' AS src (TYPE SQLITE, READ_ONLY);")
    else:
        msg = (
            f"Unsupported source_kind {source_kind!r}; expected 'sqlite' or 'postgres'"
        )
        raise ValueError(msg)
    result = con.execute(query).fetchall()
    return [
        DedupRow(
            canonical_id=str(row[0]),
            title=str(row[1]) if row[1] is not None else None,
            year=int(row[2]) if row[2] is not None else None,
            first_author=str(row[3]) if row[3] is not None else None,
        )
        for row in result
    ]


__all__ = [
    "DedupRow",
    "find_duplicate_candidates",
    "load_rows_via_duckdb",
    "run_splink_duckdb",
]
