"""SQLite store for raw responses, source records, and their links.

Fusion reads only ``records`` and ``links``, so :meth:`Store.fuse` rebuilds
every entity under another :class:`~bibliocanon.rules.FusionPolicy` without
network access. ``responses`` keeps each HTTP body as received, because a
model dump is not the payload: pydantic turns nulls into empty lists and
renames aliased keys.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Self

import httpx
from pydantic import TypeAdapter

from .fusion import fuse
from .model import EntityKind, Link, LinkKind, Pid
from .record import AnyEntity, AnyFacts, SourceRecord
from .rules import FusionPolicy

_FACTS: TypeAdapter[AnyFacts] = TypeAdapter(AnyFacts)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS responses (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    method TEXT NOT NULL,
    url TEXT NOT NULL,
    status INTEGER NOT NULL,
    content_type TEXT,
    body BLOB NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS records (
    source TEXT NOT NULL,
    entity TEXT NOT NULL,
    record_id TEXT NOT NULL,
    response_id INTEGER REFERENCES responses(id),
    fetched_at TEXT NOT NULL,
    facts TEXT NOT NULL,
    PRIMARY KEY (source, entity, record_id)
);
CREATE INDEX IF NOT EXISTS records_entity ON records (entity);
CREATE TABLE IF NOT EXISTS links (
    source TEXT NOT NULL,
    entity TEXT NOT NULL,
    record_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    scheme TEXT NOT NULL,
    value TEXT NOT NULL,
    relation TEXT,
    FOREIGN KEY (source, entity, record_id)
        REFERENCES records(source, entity, record_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS links_pid ON links (scheme, value);
CREATE INDEX IF NOT EXISTS links_record ON links (source, entity, record_id);
"""


class Store:
    """One SQLite file (or ``":memory:"``) holding responses, records, and links."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._db = sqlite3.connect(str(path))
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Commit and close the database."""
        self._db.commit()
        self._db.close()

    def add_response(self, source: str, response: httpx.Response) -> int:
        """Store one HTTP response body as received; return its row id.

        A streamed response that is still unread is stored with an empty body.
        """
        try:
            body = response.content
        except httpx.ResponseNotRead:
            body = b""
        cursor = self._db.execute(
            "INSERT INTO responses (source, method, url, status, content_type, body, fetched_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                source,
                response.request.method,
                str(response.request.url),
                response.status_code,
                response.headers.get("content-type"),
                body,
                datetime.now(UTC).isoformat(),
            ),
        )
        row_id = cursor.lastrowid
        if row_id is None:
            raise RuntimeError("SQLite returned no row id for the inserted response")
        return row_id

    def response_body(self, response_id: int) -> bytes | None:
        """Return the stored body of response ``response_id``."""
        row = self._db.execute(
            "SELECT body FROM responses WHERE id = ?", (response_id,)
        ).fetchone()
        return bytes(row[0]) if row is not None else None

    def add_records(self, records: Iterable[SourceRecord]) -> None:
        """Insert or replace records together with their links."""
        for record in records:
            key = (record.source, str(record.kind), record.record_id)
            self._db.execute(
                "DELETE FROM links WHERE source = ? AND entity = ? AND record_id = ?",
                key,
            )
            self._db.execute(
                "INSERT INTO records (source, entity, record_id, response_id, fetched_at, facts)"
                " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (source, entity, record_id) DO UPDATE SET"
                " response_id = excluded.response_id,"
                " fetched_at = excluded.fetched_at, facts = excluded.facts",
                (
                    *key,
                    record.response_id,
                    record.fetched_at.isoformat(),
                    record.facts.model_dump_json(exclude_none=True),
                ),
            )
            self._db.executemany(
                "INSERT INTO links (source, entity, record_id, kind, scheme, value, relation)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        *key,
                        str(link.kind),
                        link.pid.scheme,
                        link.pid.value,
                        link.relation,
                    )
                    for link in record.links
                ],
            )
        self._db.commit()

    def records(self, kind: EntityKind | None = None) -> list[SourceRecord]:
        """Load the stored records of ``kind`` (every kind by default) with their links."""
        links: dict[tuple[str, str, str], list[Link]] = {}
        for (
            source,
            entity,
            record_id,
            link_kind,
            scheme,
            value,
            relation,
        ) in self._db.execute(
            "SELECT source, entity, record_id, kind, scheme, value, relation"
            " FROM links ORDER BY rowid"
        ):
            links.setdefault((source, entity, record_id), []).append(
                Link(
                    kind=LinkKind(link_kind),
                    pid=Pid(scheme=scheme, value=value),
                    relation=relation,
                )
            )
        query = "SELECT source, entity, record_id, response_id, fetched_at, facts FROM records"
        params: tuple[str, ...] = ()
        if kind is not None:
            query += " WHERE entity = ?"
            params = (str(kind),)
        return [
            SourceRecord(
                source=source,
                record_id=record_id,
                response_id=response_id,
                fetched_at=datetime.fromisoformat(fetched_at),
                facts=_FACTS.validate_json(facts),
                links=links.get((source, entity, record_id), []),
            )
            for source, entity, record_id, response_id, fetched_at, facts in (
                self._db.execute(query + " ORDER BY rowid", params)
            )
        ]

    def fuse(
        self, policy: FusionPolicy | None = None, kind: EntityKind | None = None
    ) -> list[AnyEntity]:
        """Cluster and fuse the stored records of ``kind`` (every kind by default)."""
        return fuse(self.records(kind), policy)


__all__ = ["Store"]
