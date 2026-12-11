"""Turn a run's items into a downloadable file.

Formats: json, ndjson, csv (top-level scalar fields of each item), parquet
(via duckdb over a temporary NDJSON file), and pickle (a list of the
bibliofabric model instances, re-validated from the cached data).
"""

from __future__ import annotations

import csv
import io
import json
import pickle
import tempfile
from importlib import import_module
from pathlib import Path
from typing import Any

import duckdb
from pydantic import BaseModel

_MEDIA_TYPES: dict[str, str] = {
    "json": "application/json",
    "ndjson": "application/x-ndjson",
    "csv": "text/csv",
    "parquet": "application/octet-stream",
    "pickle": "application/octet-stream",
}

_EXTENSIONS = {
    "json": "json",
    "ndjson": "ndjson",
    "csv": "csv",
    "parquet": "parquet",
    "pickle": "pickle",
}


def export_media_type(fmt: str) -> str:
    """The MIME type of one export format (KeyError for an unknown format)."""
    return _MEDIA_TYPES[fmt]


def export_filename(
    run_id: int, client: str, resource: str | None, method: str, fmt: str
) -> str:
    """The download file name carried in ``Content-Disposition``."""
    stem = f"{client}-{resource or 'client'}-{method}-{run_id}"
    return f"{stem}.{_EXTENSIONS[fmt]}"


def build_export(
    fmt: str,
    items: list[dict[str, Any]],
    scalar: Any = None,
    model_path: str | None = None,
) -> bytes:
    """Build the export body of one run.

    ``items`` are the ``data`` payloads of the run's items. Runs without
    items (``count``, ``scalar``) export the scalar value for json, ndjson
    (one line), csv (one row), and pickle (the raw value).
    """
    if fmt == "json":
        payload: Any = items or scalar
        return json.dumps(payload, indent=2, default=str).encode("utf-8")
    if fmt == "ndjson":
        if items:
            lines = [json.dumps(item, default=str) for item in items]
        elif scalar is not None:
            lines = [json.dumps(scalar, default=str)]
        else:
            lines = []
        if not lines:
            return b""
        return ("\n".join(lines) + "\n").encode("utf-8")
    if fmt == "csv":
        return _build_csv(items, scalar)
    if fmt == "parquet":
        return _build_parquet(items)  # noqa: PLC0415 - duckdb is imported lazily
    if fmt == "pickle":
        return _build_pickle(items, scalar, model_path)
    msg = f"unknown export format {fmt!r}"
    raise ValueError(msg)  # noqa: RET504


def _scalar_cells(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(value, default=str)


def _build_csv(items: list[dict[str, Any]], scalar: Any) -> bytes:
    rows: list[dict[str, Any]] = []
    if items:
        for item in items:
            if isinstance(item, dict):
                rows.append({key: _scalar_cells(value) for key, value in item.items()})
            else:
                rows.append({"value": _scalar_cells(item)})
    elif scalar is not None:
        rows = [{"value": _scalar_cells(scalar)}]
    if not rows:
        return b""
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _build_parquet(items: list[dict[str, Any]]) -> bytes:
    if not items:
        msg = "this run has no items to export as parquet"
        raise ValueError(msg)

    with tempfile.TemporaryDirectory(prefix="bibliofabric-export-") as tmp:
        source = Path(tmp) / "items.ndjson"
        target = Path(tmp) / "items.parquet"
        source.write_text(
            "\n".join(json.dumps(item, default=str) for item in items) + "\n",
            encoding="utf-8",
        )
        # In memory, with single quotes escaped: the paths land inside the
        # SQL of COPY, and the temp dir comes from the environment.
        connection = duckdb.connect(":memory:")
        try:
            connection.execute(
                f"COPY (SELECT * FROM read_json_auto('{_sql_escape(source)}')) "
                f"TO '{_sql_escape(target)}' (FORMAT parquet)"
            )
        finally:
            connection.close()
        return target.read_bytes()


def _sql_escape(path: Path) -> str:
    """Escape a path for single-quoted SQL."""
    return str(path).replace("'", "''")


def _import_model(model_path: str) -> type[BaseModel]:
    """Resolve a dotted model path; only bibliofabric.* may be imported."""
    if not model_path.startswith("bibliofabric."):
        msg = f"model path {model_path!r} is not under bibliofabric.*"
        raise ValueError(msg)
    parts = model_path.split(".")
    module: Any = None
    imported = ""
    for index in range(len(parts), 0, -1):
        candidate = ".".join(parts[:index])
        try:
            module = import_module(candidate)
            imported = candidate
            break
        except ImportError:
            continue
    if module is None:
        msg = f"cannot import {model_path!r}"
        raise ValueError(msg)
    target: Any = module
    for attribute in model_path[len(imported) :].lstrip(".").split("."):
        if attribute:
            target = getattr(target, attribute)
    if not (isinstance(target, type) and issubclass(target, BaseModel)):
        msg = f"{model_path!r} is not a pydantic model"
        raise ValueError(msg)
    return target


def _build_pickle(
    items: list[dict[str, Any]], scalar: Any, model_path: str | None
) -> bytes:
    if model_path and items:
        model_cls = _import_model(model_path)
        instances = [model_cls.model_validate(item) for item in items]
        return pickle.dumps(instances)
    if items:
        return pickle.dumps(items)
    return pickle.dumps(scalar)
