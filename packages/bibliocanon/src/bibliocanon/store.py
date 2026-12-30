"""SQLite store for raw responses, source records, and their links.

Fusion reads only ``records`` and ``links``, so :meth:`Store.fuse` rebuilds
every entity under another :class:`~bibliocanon.rules.FusionPolicy` without
network access. ``responses`` keeps each HTTP body as received, because a
model dump is not the payload: pydantic turns nulls into empty lists and
renames aliased keys.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import zlib
from collections.abc import Generator, Iterable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Self

import httpx
from bibliofabric.utils import sanitize_url
from pydantic import BaseModel, Field, TypeAdapter

from .curation import (
    Dismissal,
    FusionChange,
    Pin,
    apply_pins,
    compare_fusions,
)
from .failures import SourceFailure
from .fusion import fuse, fuse_cluster
from .identity import cluster
from .model import ConflictLevel, EntityKind, Link, LinkKind, Pid
from .record import AnyEntity, AnyFacts, SourceRecord
from .rules import FusionPolicy

_FACTS: TypeAdapter[AnyFacts] = TypeAdapter(AnyFacts)
_FAILURES: TypeAdapter[list[SourceFailure]] = TypeAdapter(list[SourceFailure])
_SQL_PARAM_BATCH = 250
_CANONICAL_ID_PARTS = 5


def _chunks[T](items: Sequence[T], size: int) -> Iterator[Sequence[T]]:
    """Yield slices of ``items`` of at most ``size`` elements."""
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _parse_canonical_id(cid: str) -> tuple[EntityKind, str, str] | None:
    """Parse ``urn:biblio:<kind>:<scheme>:<value>``, preserving colons in ``value``."""
    parts = cid.split(":", _CANONICAL_ID_PARTS - 1)
    if len(parts) != _CANONICAL_ID_PARTS or parts[0] != "urn" or parts[1] != "biblio":
        return None
    kind_str, scheme, value = parts[2], parts[3], parts[4]
    if not scheme or not value:
        return None
    try:
        entity_kind = EntityKind(kind_str)
    except ValueError:
        return None
    return entity_kind, scheme, value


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
    sha256: str | None = None
    """Hex digest of the body as received; ``None`` for a row stored before digests were kept."""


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
    failures: list[SourceFailure] = Field(default_factory=list)
    """Why the ask gave no answer, or why part of its answer is missing."""
    identifier_used: dict[str, str] = Field(default_factory=dict)
    """A pid as ``scheme:value`` mapped to the identifier the source reached
    it through, as a DOI answered through its PMCID; empty for a store made
    before the trace kept it."""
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
    fetched_at TEXT NOT NULL,
    sha256 TEXT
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
    failures TEXT NOT NULL DEFAULT '[]',
    asked_at TEXT NOT NULL,
    identifier_used TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS asks_lookup ON asks (source, entity, scheme, value);
CREATE TABLE IF NOT EXISTS dismissals (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    field TEXT NOT NULL,
    sources TEXT NOT NULL,
    level TEXT NOT NULL CHECK (level IN ('minor', 'conflict')),
    reason TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS dismissals_kind ON dismissals (kind, field);
CREATE TABLE IF NOT EXISTS pins (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    canonical_id TEXT NOT NULL,
    field TEXT NOT NULL,
    source TEXT,
    value TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (canonical_id, field)
);
CREATE INDEX IF NOT EXISTS pins_kind ON pins (kind);
"""


class Store:
    """One SQLite file (or ``":memory:"``) holding responses, records, and links."""

    _BUSY_TIMEOUT_MS = 5000

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._file = str(path)
        self._db = sqlite3.connect(self._file, check_same_thread=False)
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
        """Add the body-size, compression and digest columns to the response
        table and the failure-note and routed-identifier columns to the ask
        table of stores made by older versions, and fill the size of bodies
        stored before compression. Rows that predate a column keep its
        default, so their digest stays NULL and their routed identifiers
        stay empty."""
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(responses)")}
        if "size" not in columns:
            self._db.execute(
                "ALTER TABLE responses ADD COLUMN size INTEGER NOT NULL DEFAULT 0"
            )
            self._db.execute("UPDATE responses SET size = length(body) WHERE size = 0")
        if "compressed" not in columns:
            self._db.execute(
                "ALTER TABLE responses ADD COLUMN compressed INTEGER NOT NULL DEFAULT 0"
            )
        if "sha256" not in columns:
            self._db.execute("ALTER TABLE responses ADD COLUMN sha256 TEXT")
        ask_columns = {row[1] for row in self._db.execute("PRAGMA table_info(asks)")}
        if "failures" not in ask_columns:
            self._db.execute(
                "ALTER TABLE asks ADD COLUMN failures TEXT NOT NULL DEFAULT '[]'"
            )
        if "identifier_used" not in ask_columns:
            self._db.execute(
                "ALTER TABLE asks ADD COLUMN identifier_used TEXT NOT NULL DEFAULT '{}'"
            )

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

    @contextmanager
    def transaction(self) -> Generator[Self]:
        """Group writes under the store lock into one commit; roll back on error."""
        with self._lock:
            try:
                yield self
            except BaseException:
                self._db.rollback()
                raise
            else:
                self._db.commit()

    def add_response(
        self, source: str, response: httpx.Response, *, commit: bool = True
    ) -> int:
        """Store one HTTP response body as received; return its row id.

        A streamed response that is still unread is stored with an empty
        body. The URL is stored with credential query parameters redacted,
        and the body is stored compressed with the SHA-256 of the bytes as
        received. Pass ``commit=False`` to batch writes inside
        :meth:`transaction`.
        """
        try:
            body = response.content
        except httpx.ResponseNotRead:
            body = b""
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO responses (source, method, url, status, content_type,"
                " body, size, compressed, sha256, fetched_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    source,
                    response.request.method,
                    sanitize_url(str(response.request.url)),
                    response.status_code,
                    response.headers.get("content-type"),
                    zlib.compress(body) if body else body,
                    len(body),
                    1 if body else 0,
                    hashlib.sha256(body).hexdigest(),
                    datetime.now(UTC).isoformat(),
                ),
            )
            if commit:
                self._db.commit()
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
                "SELECT id, source, method, url, status, content_type, fetched_at, size,"
                " sha256 FROM responses WHERE id = ?",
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
            sha256=row[8],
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
        failures: list[SourceFailure] | None = None,
        identifier_used: dict[str, str] | None = None,
        commit: bool = True,
    ) -> int:
        """Persist one ask of a source for one identifier, with the failures
        it carried and the identifier the source reached it through; return
        its row id.

        Pass ``commit=False`` to batch several asks into one commit and
        flush them with :meth:`commit`.
        """
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO asks (source, entity, scheme, value, outcome, record_keys,"
                " response_ids, failures, asked_at, identifier_used)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    source,
                    entity,
                    scheme,
                    value,
                    outcome,
                    json.dumps([list(key) for key in record_keys]),
                    json.dumps(response_ids),
                    json.dumps([failure.model_dump() for failure in failures or []]),
                    asked_at.isoformat(),
                    json.dumps(identifier_used or {}),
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
                " response_ids, failures, asked_at, identifier_used FROM asks"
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
            failures=_FAILURES.validate_json(row[8]),
            asked_at=datetime.fromisoformat(row[9]),
            identifier_used=json.loads(row[10]),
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

    def keys_linking(
        self,
        pid: Pid,
        *,
        kind: LinkKind | None = None,
        entity: EntityKind | None = None,
    ) -> list[tuple[str, EntityKind, str]]:
        """Record keys ``(source, kind, record_id)`` whose links carry ``pid``.

        The reverse of a record's links: which stored records point at this
        identifier, optionally only through links of ``kind`` (for example
        ``LinkKind.VERSION``) and only for records of ``entity``.
        """
        sql = (
            "SELECT DISTINCT source, entity, record_id FROM links"
            " WHERE scheme = ? AND value = ?"
        )
        params: list[str] = [pid.scheme, pid.value]
        if kind is not None:
            sql += " AND kind = ?"
            params.append(str(kind))
        if entity is not None:
            sql += " AND entity = ?"
            params.append(str(entity))
        with self._lock:
            rows = self._db.execute(
                sql + " ORDER BY source, record_id", params
            ).fetchall()
        return [(source, EntityKind(ent), record_id) for source, ent, record_id in rows]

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

    def add_records(
        self, records: Iterable[SourceRecord], *, commit: bool = True
    ) -> None:
        """Insert or replace records together with their links.

        Pass ``commit=False`` to batch writes inside :meth:`transaction`.
        """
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
            if commit:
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

    def _links(
        self, kind: EntityKind | None = None
    ) -> dict[tuple[str, str, str], list[Link]]:
        """Load stored links of ``kind`` (every kind by default), grouped by record key, in insertion order."""
        query = (
            "SELECT source, entity, record_id, kind, scheme, value, relation FROM links"
        )
        params: tuple[str, ...] = ()
        if kind is not None:
            query += " WHERE entity = ?"
            params = (str(kind),)
        links: dict[tuple[str, str, str], list[Link]] = {}
        for (
            source,
            entity,
            record_id,
            link_kind,
            scheme,
            value,
            relation,
        ) in self._db.execute(query + " ORDER BY rowid", params):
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
            links = self._links(kind)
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

    def _keys_for_same_pids(
        self, entity: str, pids: Sequence[tuple[str, str]]
    ) -> set[tuple[str, str, str]]:
        """Find record keys linking ``pids`` via ``same`` links using ``links_pid``."""
        found: set[tuple[str, str, str]] = set()
        batch_size = (_SQL_PARAM_BATCH - 2) // 2
        same = str(LinkKind.SAME)
        for batch in _chunks(pids, batch_size):
            placeholders = ", ".join("(?, ?)" for _ in batch)
            params: list[str] = [same, entity]
            for scheme, value in batch:
                params.extend((scheme, value))
            rows = self._db.execute(
                "SELECT DISTINCT source, entity, record_id FROM links"
                f" WHERE kind = ? AND entity = ? AND (scheme, value) IN (VALUES {placeholders})",
                params,
            )
            for source, ent, record_id in rows:
                found.add((source, ent, record_id))
        return found

    def _expand_same_components(
        self, targets: Sequence[tuple[EntityKind, str, str]]
    ) -> set[tuple[str, str, str]]:
        """Expand parsed ``(entity_kind, scheme, value)`` seeds across ``same`` links."""
        by_entity: dict[str, list[tuple[str, str]]] = {}
        fallback_keys: list[tuple[str, str, str]] = []
        seen_pids: set[tuple[str, str, str]] = set()
        for entity_kind, scheme, value in targets:
            entity = str(entity_kind)
            pid_key = (entity, scheme, value)
            if pid_key not in seen_pids:
                seen_pids.add(pid_key)
                by_entity.setdefault(entity, []).append((scheme, value))
            fallback_keys.append((scheme, entity, value))

        discovered: set[tuple[str, str, str]] = set()
        for entity, pids in by_entity.items():
            discovered.update(self._keys_for_same_pids(entity, pids))

        # Records without ``same`` links take their fallback canonical id from
        # ``(source, record_id)``; check direct primary-key matches in ``records``.
        key_batch_size = _SQL_PARAM_BATCH // 3
        for batch in _chunks(fallback_keys, key_batch_size):
            placeholders = ", ".join("(?, ?, ?)" for _ in batch)
            params = [part for key in batch for part in key]
            rows = self._db.execute(
                "SELECT source, entity, record_id FROM records"
                f" WHERE (source, entity, record_id) IN (VALUES {placeholders})",
                params,
            )
            for source, ent, record_id in rows:
                discovered.add((source, ent, record_id))

        frontier: set[tuple[str, str, str]] = set(discovered)
        same = str(LinkKind.SAME)
        link_key_batch = (_SQL_PARAM_BATCH - 1) // 3
        while frontier:
            new_by_entity: dict[str, list[tuple[str, str]]] = {}
            for batch in _chunks(list(frontier), link_key_batch):
                placeholders = ", ".join("(?, ?, ?)" for _ in batch)
                params = [same]
                for key in batch:
                    params.extend(key)
                rows = self._db.execute(
                    "SELECT DISTINCT entity, scheme, value FROM links"
                    f" WHERE kind = ? AND (source, entity, record_id) IN (VALUES {placeholders})",
                    params,
                )
                for ent, scheme, value in rows:
                    pid_key = (ent, scheme, value)
                    if pid_key not in seen_pids:
                        seen_pids.add(pid_key)
                        new_by_entity.setdefault(ent, []).append((scheme, value))
            if not new_by_entity:
                break
            next_frontier: set[tuple[str, str, str]] = set()
            for entity, pids in new_by_entity.items():
                for key in self._keys_for_same_pids(entity, pids):
                    if key not in discovered:
                        discovered.add(key)
                        next_frontier.add(key)
            frontier = next_frontier
        return discovered

    def _records_for_keys_ordered(
        self, keys: set[tuple[str, str, str]]
    ) -> list[SourceRecord]:
        """Load records for ``keys`` in ``rowid`` order along with their links."""
        key_list = list(keys)
        batch_size = _SQL_PARAM_BATCH // 3
        links: dict[tuple[str, str, str], list[Link]] = {}
        raw_rows: list[tuple[int, str, str, str, int | None, str, str]] = []
        for batch in _chunks(key_list, batch_size):
            placeholders = ", ".join("(?, ?, ?)" for _ in batch)
            params = [part for key in batch for part in key]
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
                " FROM links"
                f" WHERE (source, entity, record_id) IN (VALUES {placeholders})"
                " ORDER BY rowid",
                params,
            ):
                links.setdefault((source, entity, record_id), []).append(
                    Link(
                        kind=LinkKind(link_kind),
                        pid=Pid(scheme=scheme, value=value),
                        relation=relation,
                    )
                )
            raw_rows.extend(
                self._db.execute(
                    "SELECT rowid, source, entity, record_id, response_id, fetched_at, facts"
                    " FROM records"
                    f" WHERE (source, entity, record_id) IN (VALUES {placeholders})",
                    params,
                )
            )
        raw_rows.sort(key=lambda row: row[0])
        return [
            SourceRecord(
                source=source,
                record_id=record_id,
                response_id=response_id,
                fetched_at=datetime.fromisoformat(fetched_at),
                facts=_FACTS.validate_json(facts),
                links=links.get((source, entity, record_id), []),
            )
            for _rowid, source, entity, record_id, response_id, fetched_at, facts in raw_rows
        ]

    def fuse(
        self,
        policy: FusionPolicy | None = None,
        kind: EntityKind | None = None,
        *,
        curated: bool = True,
    ) -> list[AnyEntity]:
        """Cluster and fuse the stored records of ``kind`` (every kind by default).

        With ``curated`` (the default), stored :class:`~bibliocanon.curation.Pin`
        entries are applied to the fused entities, so every field a curator
        pinned carries the pinned value.
        """
        entities = fuse(self.records(kind), policy)
        if not curated:
            return entities
        pinned: dict[str, list[Pin]] = {}
        for pin in self.pins(kind=kind):
            pinned.setdefault(pin.canonical_id, []).append(pin)
        return [
            apply_pins(entity, pinned.get(entity.canonical_id, ()))
            for entity in entities
        ]

    def what_if(
        self,
        policy: FusionPolicy,
        kind: EntityKind | None = None,
        canonical_ids: Iterable[str] | None = None,
    ) -> list[FusionChange]:
        """Compare the fused entities under the default policy and under ``policy``.

        Both fusions apply stored pins, so the changes are what the policy
        alone would alter. ``canonical_ids`` restricts the comparison to those
        entities.
        """
        if canonical_ids is not None:
            wanted: set[str] | None = set(canonical_ids)
            if not wanted:
                return []
            targets: list[tuple[EntityKind, str, str]] = []
            for cid in wanted:
                parsed = _parse_canonical_id(cid)
                if parsed is None:
                    continue
                if kind is not None and parsed[0] is not kind:
                    continue
                targets.append(parsed)
            if not targets:
                return []
            with self._lock:
                keys = self._expand_same_components(targets)
                if not keys:
                    return []
                records = self._records_for_keys_ordered(keys)
        else:
            wanted = None
            records = self.records(kind)

        groups = [
            group
            for group in cluster(records)
            if wanted is None or group.canonical_id in wanted
        ]
        default = [fuse_cluster(group, None) for group in groups]
        alternative = [fuse_cluster(group, policy) for group in groups]
        return compare_fusions(default, alternative)

    def add_dismissal(self, dismissal: Dismissal) -> Dismissal:
        """Store one dismissal; return it with its row id and creation time.

        The sources are stored sorted, whatever order they arrive in.
        """
        with self._lock:
            created_at = dismissal.created_at or datetime.now(UTC)
            sources = sorted(dismissal.sources)
            cursor = self._db.execute(
                "INSERT INTO dismissals (kind, field, sources, level, reason, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    str(dismissal.kind),
                    dismissal.field,
                    json.dumps(sources),
                    str(dismissal.level),
                    dismissal.reason,
                    dismissal.note,
                    created_at.isoformat(),
                ),
            )
            self._db.commit()
            row_id = cursor.lastrowid
            if row_id is None:
                raise RuntimeError(
                    "SQLite returned no row id for the inserted dismissal"
                )
            return dismissal.model_copy(
                update={
                    "id": row_id,
                    "sources": tuple(sources),
                    "created_at": created_at,
                }
            )

    def dismissals(self, kind: EntityKind | None = None) -> list[Dismissal]:
        """Return the stored dismissals of ``kind`` (every kind by default), oldest first."""
        query = (
            "SELECT id, kind, field, sources, level, reason, note, created_at"
            " FROM dismissals"
        )
        params: tuple[str, ...] = ()
        if kind is not None:
            query += " WHERE kind = ?"
            params = (str(kind),)
        with self._lock:
            rows = list(self._db.execute(query + " ORDER BY id", params))
        return [
            Dismissal(
                id=row_id,
                kind=EntityKind(entity_kind),
                field=field,
                sources=tuple(json.loads(sources)),
                level=ConflictLevel(level),
                reason=reason,
                note=note,
                created_at=datetime.fromisoformat(created_at),
            )
            for row_id, entity_kind, field, sources, level, reason, note, created_at in rows
        ]

    def remove_dismissal(self, dismissal_id: int) -> bool:
        """Delete the dismissal with id ``dismissal_id``; ``False`` when there is none."""
        with self._lock:
            cursor = self._db.execute(
                "DELETE FROM dismissals WHERE id = ?", (dismissal_id,)
            )
            self._db.commit()
        return cursor.rowcount > 0

    def add_pin(self, pin: Pin) -> Pin:
        """Store one pin, replacing any pin for the same entity and field.

        Returns the pin with its row id and creation time.
        """
        with self._lock:
            created_at = pin.created_at or datetime.now(UTC)
            self._db.execute(
                "DELETE FROM pins WHERE canonical_id = ? AND field = ?",
                (pin.canonical_id, pin.field),
            )
            cursor = self._db.execute(
                "INSERT INTO pins (kind, canonical_id, field, source, value, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    str(pin.kind),
                    pin.canonical_id,
                    pin.field,
                    pin.source,
                    None if pin.source is not None else json.dumps(pin.value),
                    pin.note,
                    created_at.isoformat(),
                ),
            )
            self._db.commit()
            row_id = cursor.lastrowid
            if row_id is None:
                raise RuntimeError("SQLite returned no row id for the inserted pin")
            return pin.model_copy(update={"id": row_id, "created_at": created_at})

    def pins(
        self,
        *,
        kind: EntityKind | None = None,
        canonical_id: str | None = None,
    ) -> list[Pin]:
        """Return the stored pins, oldest first, filtered by kind or entity."""
        conds = ["TRUE"]
        params: list[str] = []
        if kind is not None:
            conds.append("kind = ?")
            params.append(str(kind))
        if canonical_id is not None:
            conds.append("canonical_id = ?")
            params.append(canonical_id)
        with self._lock:
            rows = list(
                self._db.execute(
                    "SELECT id, kind, canonical_id, field, source, value, note, created_at"
                    f" FROM pins WHERE {' AND '.join(conds)} ORDER BY id",
                    params,
                )
            )
        return [
            Pin(
                id=row_id,
                kind=EntityKind(entity_kind),
                canonical_id=entity_id,
                field=field,
                source=source,
                value=None if source is not None else json.loads(value),
                note=note,
                created_at=datetime.fromisoformat(created_at),
            )
            for row_id, entity_kind, entity_id, field, source, value, note, created_at in rows
        ]

    def remove_pin(self, pin_id: int) -> bool:
        """Delete the pin with id ``pin_id``; ``False`` when there is none."""
        with self._lock:
            cursor = self._db.execute("DELETE FROM pins WHERE id = ?", (pin_id,))
            self._db.commit()
        return cursor.rowcount > 0


__all__ = ["ResponseMeta", "StoredAsk", "Store"]
