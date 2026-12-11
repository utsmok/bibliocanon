"""SQLite store for raw responses, source records, and their links.

Fusion reads only ``records`` and ``links``, so :meth:`Store.fuse` rebuilds
every entity under another :class:`~bibliocanon.rules.FusionPolicy` without
network access. ``responses`` keeps each HTTP body as received, because a
model dump is not the payload: pydantic turns nulls into empty lists and
renames aliased keys.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import zlib
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Self

import httpx
from pydantic import BaseModel, TypeAdapter

from bibliofabric.utils import sanitize_url

from .fusion import fuse
from .model import EntityKind, Link, LinkKind, Pid
from .record import AnyEntity, AnyFacts, SourceRecord
from .rules import FusionPolicy

_FACTS: TypeAdapter[AnyFacts] = TypeAdapter(AnyFacts)


class ResponseMeta(BaseModel):
    """The HTTP metadata of one stored response, without its body."""

    id: int
    source: str
    method: str
    url: str
    status: int
    content_type: str | None
    fetched_at: datetime
    size: int


class StoredAsk(BaseModel):
    """One persisted ask of a source for one identifier."""

    id: int
    source: str
    entity: str
    scheme: str
    value: str
    outcome: str
    record_keys: list[tuple[str, str, str]]
    response_ids: list[int]
    asked_at: datetime


_SCHEMA = """
CREATE TABLE IF NOT EXISTS responses (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    method TEXT NOT NULL,
    url TEXT NOT NULL,
    status INTEGER NOT NULL,
    content_type TEXT,
    body BLOB NOT NULL,
    size INTEGER NOT NULL DEFAULT 0,
    compressed INTEGER NOT NULL DEFAULT 0,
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
CREATE TABLE IF NOT EXISTS asks (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    entity TEXT NOT NULL,
    scheme TEXT NOT NULL,
    value TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('found', 'not_found', 'failed')),
    record_keys TEXT NOT NULL,
    response_ids TEXT NOT NULL,
    asked_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS asks_lookup ON asks (source, entity, scheme, value);
"""


class Store:
    """One SQLite file (or ``":memory:"``) holding responses, records, and links."""

    _BUSY_TIMEOUT_MS = 5000

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._file = str(path)
        self._db = sqlite3.connect(self._file)
        self._lock = threading.RLock()
        with self._lock:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute(f"PRAGMA busy_timeout = {self._BUSY_TIMEOUT_MS}")
            if self._file != ":memory:":
                self._db.execute("PRAGMA journal_mode = WAL")
                Path(self._file).chmod(0o600)
            self._db.executescript(_SCHEMA)
            self._migrate()
            # The migration UPDATE opens an implicit transaction; leave the
            # store with no open transaction, or other connections time out.
            self._db.commit()

    def _migrate(self) -> None:
        """Add the body-size and compression columns to stores made by older
        versions, and fill the size of bodies stored before compression."""
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(responses)")}
        if "size" not in columns:
            self._db.execute(
                "ALTER TABLE responses ADD COLUMN size INTEGER NOT NULL DEFAULT 0"
            )
        if "compressed" not in columns:
            self._db.execute(
                "ALTER TABLE responses ADD COLUMN compressed INTEGER NOT NULL DEFAULT 0"
            )
        self._db.execute("UPDATE responses SET size = length(body) WHERE size = 0")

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
        with self._lock:
            self._db.commit()
            self._db.close()

    def commit(self) -> None:
        """Commit the pending writes of this store."""
        with self._lock:
            self._db.commit()

    def add_response(self, source: str, response: httpx.Response) -> int:
        """Store one HTTP response body as received; return its row id.

        A streamed response that is still unread is stored with an empty
        body. The URL is stored with credential query parameters redacted,
        and the body is stored compressed.
        """
        try:
            body = response.content
        except httpx.ResponseNotRead:
            body = b""
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO responses (source, method, url, status, content_type,"
                " body, size, compressed, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    source,
                    response.request.method,
                    sanitize_url(str(response.request.url)),
                    response.status_code,
                    response.headers.get("content-type"),
                    zlib.compress(body) if body else body,
                    len(body),
                    1 if body else 0,
                    datetime.now(UTC).isoformat(),
                ),
            )
            row_id = cursor.lastrowid
            if row_id is None:
                raise RuntimeError(
                    "SQLite returned no row id for the inserted response"
                )
            return row_id

    def response_body(self, response_id: int) -> bytes | None:
        """Return the stored body of response ``response_id``."""
        with self._lock:
            row = self._db.execute(
                "SELECT compressed, body FROM responses WHERE id = ?", (response_id,)
            ).fetchone()
        if row is None:
            return None
        body = bytes(row[1])
        return zlib.decompress(body) if row[0] else body

    def response_meta(self, response_id: int) -> ResponseMeta:
        """Return the HTTP metadata of response ``response_id``.

        Raises ``ValueError`` when the id names no stored response.
        """
        with self._lock:
            row = self._db.execute(
                "SELECT id, source, method, url, status, content_type, fetched_at, size"
                " FROM responses WHERE id = ?",
                (response_id,),
            ).fetchone()
        if row is None:
            raise ValueError(f"no stored response with id {response_id}")
        return ResponseMeta(
            id=row[0],
            source=row[1],
            method=row[2],
            url=row[3],
            status=row[4],
            content_type=row[5],
            fetched_at=datetime.fromisoformat(row[6]),
            size=int(row[7]),
        )

    def add_ask(
        self,
        *,
        source: str,
        entity: str,
        scheme: str,
        value: str,
        outcome: str,
        record_keys: list[tuple[str, str, str]],
        response_ids: list[int],
        asked_at: datetime,
        commit: bool = True,
    ) -> int:
        """Persist one ask of a source for one identifier; return its row id.

        Pass ``commit=False`` to batch several asks into one commit and
        flush them with :meth:`commit`.
        """
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO asks (source, entity, scheme, value, outcome, record_keys,"
                " response_ids, asked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    source,
                    entity,
                    scheme,
                    value,
                    outcome,
                    json.dumps([list(key) for key in record_keys]),
                    json.dumps(response_ids),
                    asked_at.isoformat(),
                ),
            )
            if commit:
                self._db.commit()
            row_id = cursor.lastrowid
            if row_id is None:
                raise RuntimeError("SQLite returned no row id for the inserted ask")
            return row_id

    def latest_ask(
        self, source: str, scheme: str, value: str, *, entity: str
    ) -> StoredAsk | None:
        """Return the most recent stored ask of ``source``, of one entity kind,
        for one pid."""
        with self._lock:
            row = self._db.execute(
                "SELECT id, source, entity, scheme, value, outcome, record_keys,"
                " response_ids, asked_at FROM asks"
                " WHERE source = ? AND entity = ? AND scheme = ? AND value = ?"
                " ORDER BY id DESC LIMIT 1",
                (source, entity, scheme, value),
            ).fetchone()
        if row is None:
            return None
        return StoredAsk(
            id=row[0],
            source=row[1],
            entity=row[2],
            scheme=row[3],
            value=row[4],
            outcome=row[5],
            record_keys=[(key[0], key[1], key[2]) for key in json.loads(row[6])],
            response_ids=json.loads(row[7]),
            asked_at=datetime.fromisoformat(row[8]),
        )

    def records_by_keys(
        self, keys: Iterable[tuple[str, EntityKind, str]]
    ) -> list[SourceRecord]:
        """Load the stored records named by ``(source, kind, record_id)`` keys.

        Keys that name no stored record are skipped; the rest keep the key order.
        """
        out: list[SourceRecord] = []
        with self._lock:
            for source, kind, record_id in keys:
                entity = str(kind)
                row = self._db.execute(
                    "SELECT response_id, fetched_at, facts FROM records"
                    " WHERE source = ? AND entity = ? AND record_id = ?",
                    (source, entity, record_id),
                ).fetchone()
                if row is None:
                    continue
                out.append(
                    SourceRecord(
                        source=source,
                        record_id=record_id,
                        response_id=row[0],
                        fetched_at=datetime.fromisoformat(row[1]),
                        facts=_FACTS.validate_json(row[2]),
                        links=self._record_links(source, entity, record_id),
                    )
                )
        return out

    def forget(
        self,
        source: str | None = None,
        kind: EntityKind | None = None,
        older_than: datetime | None = None,
    ) -> int:
        """Delete the stored asks, records, links, and orphaned responses that
        match the filter; return the number of rows removed.

        ``source`` filters by source, ``kind`` by entity kind, and ``older_than``
        by fetch or ask time. Responses are removed only when no record refers
        to them anymore.
        """
        entity = str(kind) if kind is not None else None
        removed = 0
        with self._lock:
            conds = ["TRUE"]
            params: list[str] = []
            if source is not None:
                conds.append("source = ?")
                params.append(source)
            if entity is not None:
                conds.append("entity = ?")
                params.append(entity)
            if older_than is not None:
                conds.append("asked_at < ?")
                params.append(older_than.isoformat())
            cursor = self._db.execute(
                "DELETE FROM asks WHERE " + " AND ".join(conds), params
            )
            removed += cursor.rowcount

            conds = ["TRUE"]
            params = []
            if source is not None:
                conds.append("source = ?")
                params.append(source)
            if entity is not None:
                conds.append("entity = ?")
                params.append(entity)
            if older_than is not None:
                conds.append("fetched_at < ?")
                params.append(older_than.isoformat())
            where = " AND ".join(conds)
            cursor = self._db.execute(
                "DELETE FROM links WHERE (source, entity, record_id) IN"
                f" (SELECT source, entity, record_id FROM records WHERE {where})",
                params,
            )
            removed += cursor.rowcount
            cursor = self._db.execute(f"DELETE FROM records WHERE {where}", params)
            removed += cursor.rowcount

            conds = ["TRUE"]
            params = []
            if source is not None:
                conds.append("source = ?")
                params.append(source)
            if older_than is not None:
                conds.append("fetched_at < ?")
                params.append(older_than.isoformat())
            conds.append(
                "id NOT IN (SELECT response_id FROM records WHERE response_id IS NOT NULL)"
            )
            cursor = self._db.execute(
                "DELETE FROM responses WHERE " + " AND ".join(conds), params
            )
            removed += cursor.rowcount

            self._db.commit()
        return removed

    def stats(self) -> dict[str, int | dict[str, dict[str, int]]]:
        """Return row counts per table and per source."""
        with self._lock:
            tables: dict[str, int] = {}
            for table in ("responses", "records", "links", "asks"):
                tables[table] = int(
                    self._db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                )
            sources: dict[str, dict[str, int]] = {}
            for table in ("responses", "records", "asks"):
                for src, count in self._db.execute(
                    f"SELECT source, COUNT(*) FROM {table} GROUP BY source"
                ):
                    sources.setdefault(src, {})[table] = int(count)
        return {**tables, "sources": sources}

    def add_records(self, records: Iterable[SourceRecord]) -> None:
        """Insert or replace records together with their links."""
        with self._lock:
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

    def _record_links(self, source: str, entity: str, record_id: str) -> list[Link]:
        """Load the links of one record through the ``links_record`` index."""
        return [
            Link(
                kind=LinkKind(link_kind),
                pid=Pid(scheme=scheme, value=value),
                relation=relation,
            )
            for link_kind, scheme, value, relation in self._db.execute(
                "SELECT kind, scheme, value, relation FROM links"
                " WHERE source = ? AND entity = ? AND record_id = ? ORDER BY rowid",
                (source, entity, record_id),
            )
        ]

    def _links(self) -> dict[tuple[str, str, str], list[Link]]:
        """Load every stored link, grouped by record key, in insertion order."""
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
        return links

    def records(self, kind: EntityKind | None = None) -> list[SourceRecord]:
        """Load the stored records of ``kind`` (every kind by default) with their links."""
        with self._lock:
            links = self._links()
            query = "SELECT source, entity, record_id, response_id, fetched_at, facts FROM records"
            params: tuple[str, ...] = ()
            if kind is not None:
                query += " WHERE entity = ?"
                params = (str(kind),)
            rows = list(self._db.execute(query + " ORDER BY rowid", params))
        return [
            SourceRecord(
                source=source,
                record_id=record_id,
                response_id=response_id,
                fetched_at=datetime.fromisoformat(fetched_at),
                facts=_FACTS.validate_json(facts),
                links=links.get((source, entity, record_id), []),
            )
            for source, entity, record_id, response_id, fetched_at, facts in rows
        ]

    def fuse(
        self, policy: FusionPolicy | None = None, kind: EntityKind | None = None
    ) -> list[AnyEntity]:
        """Cluster and fuse the stored records of ``kind`` (every kind by default)."""
        return fuse(self.records(kind), policy)


__all__ = ["ResponseMeta", "StoredAsk", "Store"]
