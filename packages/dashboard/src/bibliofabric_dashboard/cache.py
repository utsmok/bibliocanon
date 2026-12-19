"""The SQLite cache: HTTP exchanges, runs, entities, aliases.

One connection, one lock, WAL mode, and short reads and writes only, so
event loop and threads never wait on the cache. Bodies are zlib level 6.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import zlib
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from bibliofabric.cache import CacheEntry, SqliteCache

from .schemas import CacheBucket, CacheStats

logger = logging.getLogger(__name__)

_ZLIB_LEVEL = 6

DEFAULT_HTTP_MAX_ROWS = 2000
"""Maximum number of rows retained in the dashboard ``http`` table."""
DEFAULT_HTTP_MAX_AGE_DAYS = 30.0
"""Maximum age in days for rows retained in the dashboard ``http`` table."""
DEFAULT_HTTP_MAX_BYTES = 200 * 1024 * 1024
"""Maximum total compressed body bytes retained in the dashboard ``http`` table."""

_bypass_http_cache: ContextVar[bool] = ContextVar(
    "bibliofabric_dashboard_bypass_http_cache", default=False
)


@contextmanager
def bypass_http_cache() -> Generator[None]:
    """Skip reading from ``DashboardHttpCache`` within this context."""
    token = _bypass_http_cache.set(True)
    try:
        yield
    finally:
        _bypass_http_cache.reset(token)


class DashboardHttpCache:
    """Thread-safe ``ResponseCache`` wrapper around ``bibliofabric.cache.SqliteCache``.

    Adds per-context bypass (for ``refresh=True`` and ``max_age_hours <= 0``),
    clearing with ``VACUUM`` and WAL checkpointing, and clean shutdown.
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._cache: SqliteCache = SqliteCache(self._path)

    def get(self, key: str) -> CacheEntry | None:
        if _bypass_http_cache.get():
            return None
        with self._lock:
            return self._cache.get(key)

    def put(self, key: str, entry: CacheEntry) -> None:
        with self._lock:
            self._cache.put(key, entry)

    def evict(self, key: str) -> None:
        with self._lock:
            self._cache.evict(key)

    def clear(self, *, older_than_hours: float | None = None) -> int:
        """Delete cached HTTP entries, compact the file, and return row count."""
        with self._lock:
            self._cache.close()
            removed = 0
            try:
                conn = sqlite3.connect(self._path)
                try:
                    conn.execute("PRAGMA busy_timeout = 5000")
                    if older_than_hours is not None:
                        cutoff = (
                            datetime.now(UTC) - timedelta(hours=older_than_hours)
                        ).timestamp()
                        cursor = conn.execute(
                            "DELETE FROM responses WHERE stored_at < ?", (cutoff,)
                        )
                    else:
                        cursor = conn.execute("DELETE FROM responses")
                    removed = max(0, cursor.rowcount)
                    conn.commit()
                    _compact_sqlite(conn, "http_cache")
                finally:
                    conn.close()
            finally:
                self._cache = SqliteCache(self._path)
            return removed

    def close(self) -> None:
        with self._lock:
            self._cache.close()


def _compact_sqlite(conn: sqlite3.Connection, label: str) -> None:
    """Run ``VACUUM`` and ``wal_checkpoint(TRUNCATE)`` outside any transaction."""
    try:
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.OperationalError as error:
        logger.warning("Could not compact %s database: %s", label, error)


def _restrict(path: Path) -> None:
    """Keep a database file private to the user; it holds unredacted bodies."""
    if path.exists():
        path.chmod(_MODE_PRIVATE)


_MODE_PRIVATE = 0o600
"""File mode of the sqlite caches; they hold response bodies and run payloads."""


def compress(data: bytes) -> bytes:
    return zlib.compress(data, _ZLIB_LEVEL)


def decompress(blob: bytes | None) -> bytes:
    return zlib.decompress(blob) if blob else b""


def args_hash(
    client: str, resource: str | None, method: str, args: dict[str, Any]
) -> str:
    """Stable sha256 of the call identity, canonical JSON with sorted keys."""
    canonical = json.dumps(
        {"client": client, "resource": resource, "method": method, "args": args},
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Cache:
    """All cache reads and writes; every method holds the lock only briefly."""

    def __init__(self, path: Path) -> None:
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        _restrict(path)
        with self._lock, self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout = 5000")
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS http(
                       id INTEGER PRIMARY KEY,
                       client TEXT, method TEXT, url TEXT, status INTEGER,
                       content_type TEXT, body BLOB, size INTEGER,
                       duration_ms INTEGER, fetched_at TEXT)"""
            )
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS runs(
                       id INTEGER PRIMARY KEY,
                       client TEXT, resource TEXT, method TEXT, args TEXT,
                       args_hash TEXT, status TEXT, error TEXT, shape TEXT,
                       model TEXT, total INTEGER, scalar TEXT, item_keys TEXT,
                       inline_items BLOB, hits INTEGER, misses INTEGER,
                       http_ids TEXT, started_at TEXT, duration_ms INTEGER,
                       next_cursor TEXT)"""
            )
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS entities(
                       client TEXT, resource TEXT, key TEXT, model TEXT,
                       data BLOB, fetched_at TEXT, run_id INTEGER,
                       http_id INTEGER, partial INTEGER,
                       PRIMARY KEY (client, resource, key))"""
            )
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS aliases(
                       client TEXT, resource TEXT, alias TEXT, key TEXT,
                       PRIMARY KEY (client, resource, alias))"""
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS runs_hash ON runs(args_hash, status, id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS runs_client ON runs(client, id)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS http_client ON http(client, fetched_at)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS entities_fetched ON entities(fetched_at)"
            )
            # Databases created before ``next_cursor`` existed.
            columns = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(runs)").fetchall()
            }
            if "next_cursor" not in columns:
                self._conn.execute("ALTER TABLE runs ADD COLUMN next_cursor TEXT")
        self.prune_http()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- http -------------------------------------------------------------

    def prune_http(
        self,
        *,
        max_rows: int = DEFAULT_HTTP_MAX_ROWS,
        max_age_days: float = DEFAULT_HTTP_MAX_AGE_DAYS,
        max_bytes: int = DEFAULT_HTTP_MAX_BYTES,
    ) -> int:
        """Prune old or oversized ``http`` rows; return how many were deleted."""
        cutoff = (datetime.now(UTC) - timedelta(days=max_age_days)).isoformat()
        removed = 0
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "DELETE FROM http WHERE fetched_at < ?", (cutoff,)
            )
            removed += max(0, cursor.rowcount)
            cursor = self._conn.execute(
                "DELETE FROM http WHERE id NOT IN ("
                " SELECT id FROM http ORDER BY id DESC LIMIT ?)",
                (max_rows,),
            )
            removed += max(0, cursor.rowcount)
            total_row = self._conn.execute(
                "SELECT COALESCE(SUM(LENGTH(body)), 0) FROM http"
            ).fetchone()
            total_bytes = int(total_row[0]) if total_row is not None else 0
            if total_bytes > max_bytes:
                rows = self._conn.execute(
                    "SELECT id, COALESCE(LENGTH(body), 0) FROM http ORDER BY id ASC"
                ).fetchall()
                drop_ids: list[int] = []
                for row in rows:
                    if total_bytes <= max_bytes:
                        break
                    drop_ids.append(int(row[0]))
                    total_bytes -= int(row[1])
                if drop_ids:
                    placeholders = ", ".join("?" * len(drop_ids))
                    cursor = self._conn.execute(
                        f"DELETE FROM http WHERE id IN ({placeholders})", drop_ids
                    )
                    removed += max(0, cursor.rowcount)
        return removed

    def insert_http(self, rows: list[dict[str, Any]]) -> list[int]:
        """Store captured exchanges, bodies compressed; return their ids."""
        ids: list[int] = []
        with self._lock, self._conn:
            for row in rows:
                body = row.get("body")
                cursor = self._conn.execute(
                    """INSERT INTO http(client, method, url, status, content_type,
                           body, size, duration_ms, fetched_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (
                        row["client"],
                        row["method"],
                        row["url"],
                        row["status"],
                        row["content_type"],
                        compress(body) if body is not None else None,
                        row["size"],
                        row["duration_ms"],
                        row["fetched_at"].isoformat(),
                    ),
                )
                ids.append(int(cursor.lastrowid or 0))
        self.prune_http()
        return ids

    def get_http(self, exchange_id: int) -> dict[str, Any] | None:
        """One stored exchange, body decompressed."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM http WHERE id = ?", (exchange_id,)
            ).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["body"] = decompress(record["body"])
        return record

    def get_http_meta(self, exchange_id: int) -> dict[str, Any] | None:
        """One stored exchange without its body; no decompression."""
        with self._lock:
            row = self._conn.execute(
                """SELECT id, client, method, url, status, content_type, size,
                       duration_ms, fetched_at
                   FROM http WHERE id = ?""",
                (exchange_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    # --- runs -------------------------------------------------------------

    def insert_run(self, fields: dict[str, Any]) -> int:
        """Insert one finished run and return its id."""
        columns = (
            "client",
            "resource",
            "method",
            "args",
            "args_hash",
            "status",
            "error",
            "shape",
            "model",
            "total",
            "scalar",
            "item_keys",
            "inline_items",
            "hits",
            "misses",
            "http_ids",
            "started_at",
            "duration_ms",
            "next_cursor",
        )
        values = []
        for column in columns:
            value = fields.get(column)
            if column == "inline_items" and value is not None:
                value = compress(value)
            elif isinstance(value, datetime):
                value = value.isoformat()
            values.append(value)
        with self._lock, self._conn:
            cursor = self._conn.execute(
                f"INSERT INTO runs({', '.join(columns)}) VALUES({', '.join('?' * len(columns))})",
                values,
            )
            return int(cursor.lastrowid or 0)

    def get_run(self, run_id: int) -> dict[str, Any] | None:
        """One run row, ``inline_items`` decompressed to its JSON bytes."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["inline_items"] = decompress(record["inline_items"]) or None
        return record

    def list_runs(
        self, client: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[dict[str, Any]]:
        """Runs newest first, without the heavy ``inline_items`` blobs."""
        query = (
            "SELECT id, client, resource, method, args, status, hits, misses,"
            " item_keys, started_at, duration_ms FROM runs"
        )
        params: list[Any] = []
        if client is not None:
            query += " WHERE client = ?"
            params.append(client)
        query += " ORDER BY id DESC LIMIT ? OFFSET ?"
        params += [limit, offset]
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def delete_run(self, run_id: int) -> bool:
        """Remove one run row; its HTTP evidence stays for other runs."""
        with self._lock, self._conn:
            cursor = self._conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        return cursor.rowcount > 0

    def latest_cached_run(
        self, hash_value: str, older_than: datetime | None
    ) -> dict[str, Any] | None:
        """The newest ok run with this hash younger than the cutoff."""
        query = "SELECT * FROM runs WHERE args_hash = ? AND status = 'ok'"
        params: list[Any] = [hash_value]
        if older_than is not None:
            query += " AND started_at > ?"
            params.append(older_than.isoformat())
        query += " ORDER BY id DESC LIMIT 1"
        with self._lock:
            row = self._conn.execute(query, params).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["inline_items"] = decompress(record["inline_items"]) or None
        return record

    # --- entities and aliases ----------------------------------------------

    def find_entity(
        self, client: str, resource: str, key: str
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM entities WHERE client = ? AND resource = ? AND key = ?",
                (client, resource, key),
            ).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["data"] = decompress(record["data"])
        return record

    def find_entities(
        self, client: str, resource: str, keys: list[str]
    ) -> dict[str, dict[str, Any]]:
        """Entities for many keys at once."""
        found: dict[str, dict[str, Any]] = {}
        if not keys:
            return found
        placeholders = ", ".join("?" * len(keys))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM entities WHERE client = ? AND resource = ? "
                f"AND key IN ({placeholders})",
                (client, resource, *keys),
            ).fetchall()
        for row in rows:
            record = dict(row)
            record["data"] = decompress(record["data"])
            found[record["key"]] = record
        return found

    def upsert_entity(
        self,
        client: str,
        resource: str,
        key: str,
        model: str | None,
        data: bytes,
        fetched_at: datetime,
        run_id: int,
        http_id: int | None,
        *,
        partial: bool,
    ) -> None:
        """Store an entity; a partial record never overwrites a full one."""
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO entities(client, resource, key, model, data,
                       fetched_at, run_id, http_id, partial)
                   VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(client, resource, key) DO UPDATE SET
                       model = excluded.model,
                       data = excluded.data,
                       fetched_at = excluded.fetched_at,
                       run_id = excluded.run_id,
                       http_id = excluded.http_id,
                       partial = excluded.partial
                   WHERE excluded.partial = 0 OR entities.partial = 1""",
                (
                    client,
                    resource,
                    key,
                    model,
                    compress(data),
                    fetched_at.isoformat(),
                    run_id,
                    http_id,
                    int(partial),
                ),
            )

    def upsert_alias(self, client: str, resource: str, alias: str, key: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO aliases(client, resource, alias, key)
                   VALUES(?,?,?,?)
                   ON CONFLICT(client, resource, alias) DO UPDATE SET key = excluded.key""",
                (client, resource, alias, key),
            )

    def find_aliases(
        self, client: str, resource: str, aliases: list[str]
    ) -> dict[str, str]:
        found: dict[str, str] = {}
        if not aliases:
            return found
        placeholders = ", ".join("?" * len(aliases))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT alias, key FROM aliases WHERE client = ? AND resource = ? "
                f"AND alias IN ({placeholders})",
                (client, resource, *aliases),
            ).fetchall()
        return {row["alias"]: row["key"] for row in rows}

    def upsert_entities_batch(
        self,
        rows: list[tuple[str, str, str, str | None, bytes, str, int, int | None, int]],
    ) -> None:
        """Store many entities in one transaction; partials never win over fulls."""
        if not rows:
            return
        compressed = [
            (
                client,
                resource,
                key,
                model,
                compress(data),
                fetched_at,
                run_id,
                http_id,
                partial,
            )
            for client, resource, key, model, data, fetched_at, run_id, http_id, partial in rows
        ]
        with self._lock, self._conn:
            self._conn.executemany(
                """INSERT INTO entities(client, resource, key, model, data,
                       fetched_at, run_id, http_id, partial)
                   VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(client, resource, key) DO UPDATE SET
                       model = excluded.model,
                       data = excluded.data,
                       fetched_at = excluded.fetched_at,
                       run_id = excluded.run_id,
                       http_id = excluded.http_id,
                       partial = excluded.partial
                    WHERE excluded.partial = 0 OR entities.partial = 1""",
                compressed,
            )

    def upsert_aliases_batch(self, rows: list[tuple[str, str, str, str]]) -> None:
        if not rows:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                """INSERT INTO aliases(client, resource, alias, key)
                   VALUES(?,?,?,?)
                   ON CONFLICT(client, resource, alias) DO UPDATE SET key = excluded.key""",
                rows,
            )

    # --- stats and clear ----------------------------------------------------

    def stats(self) -> CacheStats:
        """Everything the cache holds, one bucket per client resource."""
        with self._lock:
            entity_rows = self._conn.execute(
                """SELECT client, resource, COUNT(*) AS n,
                       SUM(LENGTH(data)) AS bytes,
                       MIN(fetched_at) AS oldest, MAX(fetched_at) AS newest
                   FROM entities GROUP BY client, resource"""
            ).fetchall()
            run_rows = self._conn.execute(
                """SELECT client, resource, COUNT(*) AS n,
                       SUM(LENGTH(inline_items)) AS bytes,
                       MIN(started_at) AS oldest, MAX(started_at) AS newest
                   FROM runs GROUP BY client, resource"""
            ).fetchall()
            http_rows = self._conn.execute(
                """SELECT client, COUNT(*) AS n, SUM(LENGTH(body)) AS bytes,
                       MIN(fetched_at) AS oldest, MAX(fetched_at) AS newest
                   FROM http GROUP BY client"""
            ).fetchall()

        buckets: dict[tuple[str, str | None], dict[str, Any]] = {}

        def bucket(client: str, resource: str | None) -> dict[str, Any]:
            return buckets.setdefault(
                (client, resource),
                {
                    "scope": "client",
                    "name": client,
                    "resource": resource,
                    "entities": 0,
                    "runs": 0,
                    "http_responses": 0,
                    "bytes": 0,
                    "oldest": None,
                    "newest": None,
                },
            )

        def extend(client: str, resource: str | None, row: Any, count: str) -> None:
            entry = bucket(client, resource)
            entry[count] += row["n"]
            entry["bytes"] += row["bytes"] or 0
            # MIN/MAX above already compare ISO timestamps as strings.
            for bound in ("oldest", "newest"):
                if row[bound] is None:
                    continue
                if entry[bound] is None:
                    entry[bound] = row[bound]
                elif bound == "oldest":
                    entry[bound] = min(entry[bound], row[bound])
                else:
                    entry[bound] = max(entry[bound], row[bound])

        for row in entity_rows:
            extend(row["client"], row["resource"], row, "entities")
        for row in run_rows:
            extend(row["client"], row["resource"], row, "runs")
        for row in http_rows:
            extend(row["client"], None, row, "http_responses")

        parsed = []
        total = 0
        for (client, resource), entry in buckets.items():
            total += entry["bytes"]
            parsed.append(
                CacheBucket(
                    scope="client",
                    name=client,
                    resource=resource,
                    entities=entry["entities"],
                    runs=entry["runs"],
                    http_responses=entry["http_responses"],
                    bytes=entry["bytes"],
                    oldest=_parse_dt(entry["oldest"]),
                    newest=_parse_dt(entry["newest"]),
                )
            )
        parsed.sort(key=lambda item: (item.name, item.resource or ""))
        return CacheStats(buckets=parsed, total_bytes=total)

    def clear_client(
        self,
        name: str | None = None,
        resource: str | None = None,
        older_than_hours: float | None = None,
    ) -> int:
        """Delete cached client data; return how many rows went away."""
        cutoff = (
            (datetime.now(UTC) - timedelta(hours=older_than_hours)).isoformat()
            if older_than_hours is not None
            else None
        )
        removed = 0
        with self._lock, self._conn:
            for table, column in (
                ("entities", "fetched_at"),
                ("runs", "started_at"),
                ("http", "fetched_at"),
            ):
                conditions = []
                params: list[Any] = []
                if name is not None:
                    conditions.append("client = ?")
                    params.append(name)
                if resource is not None and table in ("entities", "aliases", "runs"):
                    conditions.append("resource = ?")
                    params.append(resource)
                if cutoff is not None:
                    conditions.append(f"{column} < ?")
                    params.append(cutoff)
                where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
                cursor = self._conn.execute(f"DELETE FROM {table}{where}", params)
                removed += cursor.rowcount
            # Aliases carry no timestamp of their own; drop those whose entity
            # is gone, so an ``older_than`` clear cannot crash on a column the
            # table does not have. Entities kept by the cutoff keep theirs.
            conditions = []
            params = []
            if name is not None:
                conditions.append("aliases.client = ?")
                params.append(name)
            if resource is not None:
                conditions.append("aliases.resource = ?")
                params.append(resource)
            conditions.append(
                "NOT EXISTS (SELECT 1 FROM entities e WHERE e.client ="
                " aliases.client AND e.resource = aliases.resource"
                " AND e.key = aliases.key)"
            )
            cursor = self._conn.execute(
                f"DELETE FROM aliases WHERE {' AND '.join(conditions)}", params
            )
            removed += cursor.rowcount
        with self._lock:
            _compact_sqlite(self._conn, "cache")
        return removed


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None
