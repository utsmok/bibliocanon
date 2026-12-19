"""Execute one ``RunRequest``: cache logic, HTTP capture, error capture.

``get`` and ``batch_get`` cache per entity, so a repeat ``get`` makes no
HTTP request and a ``batch_get`` asks the source only for the missing ids.
Every other method reuses the newest ok run with the same arguments while
it is younger than the cache age. A run's wall time excludes the catalog
lookup and the cache persistence.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from urllib.parse import parse_qs, unquote, urlsplit

from bibliofabric import BibliofabricError
from pydantic import BaseModel

from . import registry
from .cache import Cache, args_hash, bypass_http_cache
from .pool import Capture, ClientPool, PendingExchange, Recorder, redact_url
from .schemas import (
    CacheSummary,
    HttpExchange,
    ResultShape,
    RunError,
    RunItem,
    RunRequest,
    RunResult,
)
from .settings import SettingsStore

logger = logging.getLogger(__name__)

_INLINE_LIMIT = 50
_COLLECT_DEFAULT_LIMIT = 25
_COLLECT_MAX_LIMIT = 1000

CacheMode = Literal["fresh", "cached", "partial"]

_UNKNOWN_METHOD = "__unknown__"


class UnknownTarget(LookupError):
    """The run names a client, resource, or method the catalog does not have."""


class InvalidArgs(ValueError):
    """The run's arguments do not fit the method."""


def find_method(client: str, resource: str | None, method: str) -> tuple[Any, Any, Any]:
    """Return (client spec, resource spec or None, method spec) from the catalog."""
    catalog = registry.get_catalog()
    client_spec = next(
        (item for item in catalog.clients if item.module == client), None
    )
    if client_spec is None:
        msg = f"unknown client {client!r}"
        raise UnknownTarget(msg)
    if resource is None:
        method_spec = next(
            (item for item in client_spec.client_methods if item.name == method), None
        )
        if method_spec is None:
            msg = f"client {client!r} has no method {method!r}"
            raise UnknownTarget(msg)
        return client_spec, None, method_spec
    resource_spec = next(
        (item for item in client_spec.resources if item.name == resource), None
    )
    if resource_spec is None:
        msg = f"client {client!r} has no resource {resource!r}"
        raise UnknownTarget(msg)
    method_spec = next(
        (item for item in resource_spec.methods if item.name == method), None
    )
    if method_spec is None:
        msg = f"resource {client!r}.{resource!r} has no method {method!r}"
        raise UnknownTarget(msg)
    return client_spec, resource_spec, method_spec


def _coerce_arg(  # noqa: PLR0911 - one branch per argument kind
    kind: str, choices: list[str], value: Any, original_choices: list[Any]
) -> Any:
    if value is None:
        return None
    if kind == "integer":
        try:
            return int(value)
        except (TypeError, ValueError) as error:
            raise InvalidArgs(f"{value!r} is not an integer") from error
    if kind == "number":
        try:
            return float(value)
        except (TypeError, ValueError) as error:
            raise InvalidArgs(f"{value!r} is not a number") from error
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        text = str(value).lower()
        truthy = text in ("true", "1", "yes")
        if not truthy and text not in ("false", "0", "no"):
            msg = f"cannot read {value!r} as a boolean"
            raise InvalidArgs(msg)
        return truthy
    if kind == "date":
        text = str(value)
        try:
            return date.fromisoformat(text)
        except ValueError:
            try:
                return datetime.fromisoformat(text)
            except ValueError as error:
                raise InvalidArgs(f"{value!r} is not a date") from error
    if kind == "string_list":
        raw_items = value if isinstance(value, list) else [value]
        return [str(item) for item in raw_items]
    if kind == "enum" and choices:
        # Hand the method the literal value or enum member behind the choice,
        # not the string the form sent.
        text = str(value)
        if text not in choices:
            msg = f"{value!r} is not one of {', '.join(choices)}"
            raise InvalidArgs(msg)
        position = choices.index(text)
        if position >= len(original_choices):
            return value
        return original_choices[position]
    return value


def _json_safe(value: Any) -> Any:
    """``value`` when JSON can carry it, else ``None``."""
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return None
    return value


def _coerce_args(method_spec: Any, args: dict[str, Any]) -> dict[str, Any]:
    known = {param.name: param for param in method_spec.params}
    unknown = sorted(set(args) - set(known))
    if unknown:
        msg = f"unknown arguments: {', '.join(unknown)}"
        raise InvalidArgs(msg)
    coerced: dict[str, Any] = {}
    for name, value in args.items():
        param = known[name]
        coerced[name] = _coerce_arg(
            param.type, param.choices, value, param._original_choices
        )
    missing = [
        param.name
        for param in method_spec.params
        if param.required and coerced.get(param.name) is None
    ]
    if missing:
        msg = f"missing required arguments: {', '.join(missing)}"
        raise InvalidArgs(msg)
    return coerced


def _resource_obj(target: Any, resource: str) -> Any:
    """The resource object of ``resource``; names may be dotted (``v2.searches``)."""
    obj: Any = target
    for part in resource.split("."):
        obj = getattr(obj, part)
    return obj


def _serialize_value(entity: Any) -> dict[str, Any]:
    """One result value as JSON for a run item.

    Models dump whole; plain values (``list[str]``, ``dict[str, int]``, ...)
    keep their shape inside ``{"value": ...}`` so ``RunItem.data`` stays an
    object.
    """
    if isinstance(entity, BaseModel):
        return entity.model_dump(mode="json")
    if isinstance(entity, Mapping):
        return {
            "value": {str(key): _serialize_value(item) for key, item in entity.items()}
        }
    if isinstance(entity, (list, tuple, frozenset)):
        return {"value": [_serialize_value(item) for item in entity]}
    return {"value": entity if _json_safe(entity) is not None else str(entity)}


@dataclass
class _Outcome:
    """What a run produced, before persistence."""

    status: Literal["ok", "error"] = "ok"
    shape: ResultShape = "scalar"
    model: str | None = None
    items: list[RunItem] = field(default_factory=list)
    hits: int = 0
    misses: int = 0
    mode: CacheMode = "fresh"
    total: int | None = None
    scalar: Any = None
    error: RunError | None = None
    recorder: Recorder | None = None
    referenced_http_ids: list[int] = field(default_factory=list)
    entity_upserts: list[tuple[str, dict[str, Any], bool]] = field(default_factory=list)
    aliases: list[tuple[str, str]] = field(default_factory=list)
    resource: str | None = None
    select_used: bool = False
    next_cursor: str | None = None


class _Clock:
    """Wall time of the cache lookups plus the client call, nothing else."""

    def __init__(self) -> None:
        self._start = time.perf_counter()
        self.elapsed_ms = 0

    def stop(self) -> None:
        self.elapsed_ms = int((time.perf_counter() - self._start) * 1000)


class Runner:
    """Runs one client call with the cache in between."""

    def __init__(
        self, pool: ClientPool, cache: Cache, settings_store: SettingsStore
    ) -> None:
        self._pool = pool
        self._cache = cache
        self._settings = settings_store

    def _max_age(self, request: RunRequest) -> float:
        if request.max_age_hours is not None:
            return request.max_age_hours
        return self._settings.dashboard_settings().cache.max_age_hours

    def _cutoff(self, max_age: float) -> datetime | None:
        if max_age <= 0:
            return None
        return datetime.now(UTC) - timedelta(hours=max_age)

    async def run(self, request: RunRequest) -> RunResult:
        """Execute the call and record it; a raised error becomes an error run."""
        _client_spec, resource_spec, method_spec = find_method(
            request.client, request.resource, request.method
        )
        args = _coerce_args(method_spec, request.args)
        if request.method == "collect" and resource_spec is not None:
            limit = args.get("limit")
            if limit is None:
                args["limit"] = _COLLECT_DEFAULT_LIMIT
            elif limit > _COLLECT_MAX_LIMIT:
                msg = f"collect limit must be at most {_COLLECT_MAX_LIMIT}"
                raise InvalidArgs(msg)
        hash_value = args_hash(request.client, request.resource, request.method, args)
        started_at = datetime.now(UTC)
        clock = _Clock()
        outcome: _Outcome
        try:
            outcome = await self._execute(
                request, resource_spec, method_spec, args, clock
            )
        except Exception as error:
            clock.stop()
            outcome = _Outcome(status="error", error=self._run_error(error))
        return self._persist(request, args, hash_value, started_at, clock, outcome)

    # --- execution --------------------------------------------------------

    async def _execute(
        self,
        request: RunRequest,
        resource_spec: Any,
        method_spec: Any,
        args: dict[str, Any],
        clock: _Clock,
    ) -> _Outcome:
        if method_spec.cacheable_per_entity and request.method == "get":
            if set(args) - {"id"}:
                # Extra arguments (select, language, ...) change the record;
                # the per-entity cache only keys on the id, so skip it.
                return await self._run_generic(
                    request, resource_spec, method_spec, args, clock
                )
            return await self._run_get(request, resource_spec, args, clock)
        if method_spec.cacheable_per_entity and request.method == "batch_get":
            if set(args) - {"ids"}:
                return await self._run_generic(
                    request, resource_spec, method_spec, args, clock
                )
            return await self._run_batch_get(request, resource_spec, args, clock)
        return await self._run_generic(request, resource_spec, method_spec, args, clock)

    async def _run_get(
        self,
        request: RunRequest,
        resource_spec: Any,
        args: dict[str, Any],
        clock: _Clock,
    ) -> _Outcome:
        client = request.client
        resource = request.resource or ""
        max_age = self._max_age(request)
        cutoff = self._cutoff(max_age)
        requested = str(args["id"])
        if not request.refresh and cutoff is not None:
            key = self._cache.find_aliases(client, resource, [requested]).get(
                requested, requested
            )
            entity = self._cache.find_entity(client, resource, key)
            if (
                entity is not None
                and not entity["partial"]
                and (_age_hours(entity["fetched_at"]) < max_age)
            ):
                clock.stop()
                item = RunItem(
                    key=entity["key"],
                    data=json.loads(entity["data"]),
                    fetched_at=datetime.fromisoformat(entity["fetched_at"]),
                    from_cache=True,
                    http_id=entity["http_id"],
                    partial=bool(entity["partial"]),
                )
                return _Outcome(
                    shape="one",
                    model=resource_spec.model if resource_spec else None,
                    items=[item],
                    hits=1,
                    misses=0,
                    mode="cached",
                    referenced_http_ids=[item.http_id] if item.http_id else [],
                )
        skip_http_cache = request.refresh or max_age <= 0
        async with self._pool.borrow(client) as target:
            resource_obj = _resource_obj(target, resource)
            with (
                bypass_http_cache() if skip_http_cache else nullcontext(),
                Capture() as recorder,
            ):
                model = await resource_obj.get(**args)
        clock.stop()
        data = model.model_dump(mode="json")
        key = str(getattr(model, "id", None) or requested)
        partial = bool(args.get("select"))
        exchange_index = len(recorder.pending) - 1 if recorder.pending else None
        return _Outcome(
            shape="one",
            model=resource_spec.model if resource_spec else None,
            items=[
                _fresh_item(
                    key,
                    data,
                    recorder,
                    partial=partial,
                    exchange_index=exchange_index,
                )
            ],
            hits=0,
            misses=1,
            mode="fresh",
            recorder=recorder,
            entity_upserts=[(key, data, partial)],
            aliases=[(requested, key)] if key != requested else [],
            resource=resource,
            select_used=partial,
        )

    async def _run_batch_get(
        self,
        request: RunRequest,
        resource_spec: Any,
        args: dict[str, Any],
        clock: _Clock,
    ) -> _Outcome:
        client = request.client
        resource = request.resource or ""
        max_age = self._max_age(request)
        cutoff = self._cutoff(max_age)
        ids = [str(item) for item in args.get("ids", [])]
        others = {name: value for name, value in args.items() if name != "ids"}
        cached: dict[str, dict[str, Any]] = {}
        cache_meta: dict[str, dict[str, Any]] = {}
        if not request.refresh and cutoff is not None:
            aliases = self._cache.find_aliases(client, resource, ids)
            keys = {alias: aliases.get(alias, alias) for alias in ids}
            entities = self._cache.find_entities(
                client, resource, list(dict.fromkeys(keys.values()))
            )
            for alias in ids:
                entity = entities.get(keys[alias])
                if (
                    entity is not None
                    and not entity["partial"]
                    and (_age_hours(entity["fetched_at"]) < max_age)
                ):
                    cached[alias] = json.loads(entity["data"])
                    cache_meta[alias] = entity
        misses = [alias for alias in ids if alias not in cached]
        fetched: dict[str, dict[str, Any]] = {}
        keys: dict[str, str] = {}
        recorder: Recorder | None = None
        skip_http_cache = request.refresh or max_age <= 0
        if misses:
            async with self._pool.borrow(client) as target:
                resource_obj = _resource_obj(target, resource)
                with (
                    bypass_http_cache() if skip_http_cache else nullcontext(),
                    Capture() as capture,
                ):
                    models = await resource_obj.batch_get(ids=misses, **others)
            recorder = capture
            for returned_key, value in models.items():
                key = str(getattr(value, "id", None) or returned_key)
                keys[str(returned_key)] = key
                fetched[key] = value.model_dump(mode="json")
        clock.stop()
        select_used = bool(args.get("select"))
        outcome = _Outcome(
            shape="map",
            model=resource_spec.model if resource_spec else None,
            hits=len(cached),
            misses=len(misses),
            mode="cached" if not misses else ("partial" if cached else "fresh"),
            recorder=recorder,
            resource=resource,
            select_used=select_used,
        )
        for alias in ids:
            if alias in cached:
                entity = cache_meta[alias]
                outcome.items.append(
                    RunItem(
                        key=entity["key"],
                        data=cached[alias],
                        fetched_at=datetime.fromisoformat(entity["fetched_at"]),
                        from_cache=True,
                        http_id=entity["http_id"],
                        partial=bool(entity["partial"]),
                    )
                )
                if entity["http_id"]:
                    outcome.referenced_http_ids.append(entity["http_id"])
            elif (canonical_key := keys.get(alias, alias)) in fetched:
                outcome.items.append(
                    _fresh_item(
                        canonical_key,
                        fetched[canonical_key],
                        recorder,
                        partial=select_used,
                    )
                )
                outcome.entity_upserts.append(
                    (canonical_key, fetched[canonical_key], select_used)
                )
                if canonical_key != alias:
                    outcome.aliases.append((alias, canonical_key))
        return outcome

    async def _run_generic(
        self,
        request: RunRequest,
        resource_spec: Any,
        method_spec: Any,
        args: dict[str, Any],
        clock: _Clock,
    ) -> _Outcome:
        client = request.client
        resource = request.resource
        max_age = self._max_age(request)
        cutoff = self._cutoff(max_age)
        if not request.refresh and cutoff is not None:
            previous = self._cache.latest_cached_run(
                args_hash(client, resource, request.method, args), cutoff
            )
            if previous is not None:
                clock.stop()
                items = [
                    RunItem.model_validate(item)
                    for item in json.loads(previous["inline_items"] or b"[]")
                ]
                prior_ids = json.loads(previous["http_ids"] or "[]")
                scalar = json.loads(previous["scalar"]) if previous["scalar"] else None
                return _Outcome(
                    shape=previous["shape"],
                    model=previous["model"],
                    items=items,
                    hits=len(items),
                    misses=0,
                    mode="cached",
                    total=previous["total"],
                    next_cursor=previous["next_cursor"],
                    scalar=scalar,
                    referenced_http_ids=[int(i) for i in prior_ids],
                )
        skip_http_cache = request.refresh or max_age <= 0
        async with self._pool.borrow(client) as target:
            target_obj = target if resource is None else _resource_obj(target, resource)
            func = getattr(target_obj, request.method)
            with (
                bypass_http_cache() if skip_http_cache else nullcontext(),
                Capture() as recorder,
            ):
                raw = await func(**args)
        clock.stop()
        model_path = resource_spec.model if resource_spec is not None else None
        select_used = bool(args.get("select"))
        outcome = _Outcome(
            shape=method_spec.shape,
            model=model_path,
            recorder=recorder,
            resource=resource,
            select_used=select_used,
            misses=1,
        )
        if outcome.shape == "one":
            if raw is None:
                # ``first()`` with no match is a valid empty answer.
                pass
            else:
                data = _serialize_value(raw)
                key = str(getattr(raw, "id", None) or "0")
                outcome.items = [_fresh_item(key, data, recorder, partial=select_used)]
                outcome.entity_upserts = [(key, data, select_used)]
        elif outcome.shape == "page":
            outcome.total = raw.total
            outcome.next_cursor = raw.next_cursor
            outcome.items = _items_from_sequence(raw.results, recorder, outcome)
        elif outcome.shape == "many":
            outcome.items = _items_from_sequence(raw, recorder, outcome)
        elif outcome.shape == "map":
            for name, entity in raw.items():
                data = _serialize_value(entity)
                key = str(getattr(entity, "id", None) or name)
                outcome.items.append(
                    _fresh_item(key, data, recorder, partial=select_used)
                )
                if isinstance(entity, BaseModel):
                    outcome.entity_upserts.append((key, data, select_used))
        else:
            outcome.scalar = (
                raw
                if isinstance(raw, (str, int, float, bool, type(None)))
                else str(raw)
            )
        return outcome

    # --- persistence --------------------------------------------------------

    def _persist(
        self,
        request: RunRequest,
        args: dict[str, Any],
        hash_value: str,
        started_at: datetime,
        clock: _Clock,
        outcome: _Outcome,
    ) -> RunResult:
        # Store this run's fresh exchanges; remap item links from pending
        # positions to stored ids.
        exchange_ids: list[int] = []
        if outcome.recorder is not None and outcome.recorder.pending:
            exchange_ids = self._cache.insert_http(
                [
                    {
                        "client": exchange.client,
                        "method": exchange.method,
                        "url": exchange.url,
                        "status": exchange.status,
                        "content_type": exchange.content_type,
                        "body": exchange.body,
                        "size": exchange.size,
                        "duration_ms": exchange.duration_ms,
                        "fetched_at": exchange.fetched_at,
                    }
                    for exchange in outcome.recorder.pending
                ]
            )
            for item in outcome.items:
                if (
                    not item.from_cache
                    and item.http_id is not None
                    and (0 <= item.http_id < len(exchange_ids))
                ):
                    item.http_id = exchange_ids[item.http_id]
            outcome.referenced_http_ids.extend(exchange_ids)
        # The run row first, so entities can reference it.
        item_by_key = {item.key: item for item in outcome.items}
        run_id = self._cache.insert_run(
            {
                "client": request.client,
                "resource": request.resource,
                "method": request.method,
                "args": json.dumps(args, default=str),
                "args_hash": hash_value,
                "status": outcome.status,
                "error": json.dumps(outcome.error.model_dump(mode="json"))
                if outcome.error
                else None,
                "shape": outcome.shape,
                "model": outcome.model,
                "total": outcome.total,
                "scalar": json.dumps(outcome.scalar, default=str)
                if outcome.scalar is not None
                else None,
                "item_keys": json.dumps([item.key for item in outcome.items]),
                "inline_items": json.dumps(
                    [item.model_dump(mode="json") for item in outcome.items],
                    default=str,
                ).encode("utf-8"),
                "hits": outcome.hits,
                "misses": outcome.misses,
                "http_ids": json.dumps(outcome.referenced_http_ids),
                "started_at": started_at,
                "duration_ms": clock.elapsed_ms,
                "next_cursor": outcome.next_cursor,
            }
        )
        # Entities and aliases of this run, linked to the run and its exchanges.
        resource = outcome.resource or request.resource or ""
        if outcome.entity_upserts and resource:
            entity_rows = []
            for key, data, partial in outcome.entity_upserts:
                linked = item_by_key.get(key)
                fetched_at = linked.fetched_at if linked else datetime.now(UTC)
                partial_flag = partial or bool(linked.partial) if linked else partial
                entity_rows.append(
                    (
                        request.client,
                        resource,
                        key,
                        outcome.model,
                        json.dumps(data, default=str).encode("utf-8"),
                        fetched_at.isoformat(),
                        run_id,
                        linked.http_id if linked else None,
                        int(partial_flag),
                    )
                )
            self._cache.upsert_entities_batch(entity_rows)
            self._cache.upsert_aliases_batch(
                [
                    (request.client, resource, alias, key)
                    for alias, key in outcome.aliases
                ]
            )
        http = [
            _exchange_view(exchange, stored_id)
            for exchange, stored_id in zip(
                outcome.recorder.pending if outcome.recorder else [],
                exchange_ids,
                strict=False,
            )
        ]
        for stored_id in outcome.referenced_http_ids:
            if stored_id in exchange_ids:
                continue
            row = self._cache.get_http_meta(stored_id)
            if row is not None:
                http.append(
                    HttpExchange(
                        id=stored_id,
                        body_url=f"/api/http/{stored_id}",
                        method=row["method"],
                        url=row["url"],
                        status=row["status"],
                        content_type=row["content_type"],
                        size=row["size"],
                        duration_ms=row["duration_ms"],
                        fetched_at=datetime.fromisoformat(row["fetched_at"]),
                        reused=True,
                    )
                )
        return RunResult(
            id=run_id,
            client=request.client,
            resource=request.resource,
            method=request.method,
            args=args,
            status=outcome.status,
            started_at=started_at,
            duration_ms=clock.elapsed_ms,
            item_count=len(outcome.items),
            cache=CacheSummary(
                mode=outcome.mode, hits=outcome.hits, misses=outcome.misses
            ),
            error=outcome.error,
            shape=outcome.shape,
            model=outcome.model,
            total=outcome.total,
            next_cursor=outcome.next_cursor,
            scalar=outcome.scalar,
            items=outcome.items[:_INLINE_LIMIT],
            http=http,
        )

    def _run_error(self, error: Exception) -> RunError:
        url: str | None = None
        if isinstance(error, BibliofabricError):
            request_obj = getattr(error, "request", None)
            if request_obj is not None:
                try:
                    url = redact_url(str(request_obj.url))
                except RuntimeError:
                    url = None
        return RunError(
            type=type(error).__name__,
            message=str(error) or error.__class__.__name__,
            status_code=getattr(error, "status_code", None),
            url=url,
        )


def _items_from_sequence(
    entities: Any, recorder: Recorder | None, outcome: _Outcome
) -> list[RunItem]:
    items: list[RunItem] = []
    for position, entity in enumerate(entities):
        data = _serialize_value(entity)
        key = str(getattr(entity, "id", None) or position)
        items.append(_fresh_item(key, data, recorder, partial=outcome.select_used))
        if isinstance(entity, BaseModel):
            outcome.entity_upserts.append((key, data, outcome.select_used))
    return items


def _age_hours(iso_timestamp: str) -> float:
    fetched = datetime.fromisoformat(iso_timestamp)
    return (datetime.now(UTC) - fetched).total_seconds() / 3600


_ID_FIELD_NAMES = frozenset({"id", "@id", "doi", "DOI", "orcid", "ror", "identifier"})


def _key_candidates(key: str) -> set[str]:
    """Normalized exact forms of ``key`` (full value plus URL tail)."""
    cleaned = key.strip()
    if not cleaned:
        return set()
    candidates = {cleaned}
    if "/" in cleaned:
        tail = cleaned.rsplit("/", 1)[-1]
        if tail:
            candidates.add(tail)
    return candidates


def _json_contains_key(node: Any, candidates: set[str]) -> bool:
    """True when parsed JSON holds an exact id field or dict key matching ``candidates``."""
    if isinstance(node, dict):
        for name, value in node.items():
            if isinstance(name, str) and name in candidates:
                return True
            if name in _ID_FIELD_NAMES and isinstance(value, (str, int)):
                value_str = str(value)
                if value_str in candidates or (
                    "/" in value_str and value_str.rsplit("/", 1)[-1] in candidates
                ):
                    return True
            if isinstance(value, (dict, list)) and _json_contains_key(
                value, candidates
            ):
                return True
        return False
    if isinstance(node, list):
        return any(_json_contains_key(item, candidates) for item in node)
    return False


def _url_matches_key(url: str, candidates: set[str]) -> bool:
    """True when a URL path segment or query parameter token exactly matches ``candidates``."""
    if not url:
        return False
    parts = urlsplit(url)
    path = unquote(parts.path)
    for segment in path.split("/"):
        if segment and segment in candidates:
            return True
    for values in parse_qs(parts.query).values():
        for value in values:
            decoded = unquote(value)
            if decoded in candidates:
                return True
            for token in re.split(r"[,|;]", decoded):
                stripped = token.strip()
                if stripped in candidates:
                    return True
                if ":" in stripped and stripped.split(":", 1)[1] in candidates:
                    return True
    return False


def _matches_exchange(key: str, exchange: PendingExchange) -> bool:
    """Structurally match an item ``key`` to an HTTP exchange without raw substrings."""
    candidates = _key_candidates(key)
    if not candidates:
        return False
    if _url_matches_key(exchange.url, candidates):
        return True
    body = exchange.body
    if not body:
        return False
    content_type = (exchange.content_type or "").lower()
    stripped = body.lstrip()
    looks_json = "json" in content_type or stripped.startswith((b"{", b"["))
    if looks_json:
        try:
            parsed = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            parsed = None
        if parsed is not None:
            return _json_contains_key(parsed, candidates)
        return False
    looks_xml = "xml" in content_type or stripped.startswith(b"<")
    if looks_xml:
        text = body.decode("utf-8", errors="replace")
        return any(
            re.search(rf"(?<![\w:/-]){re.escape(candidate)}(?![\w-])", text) is not None
            for candidate in candidates
        )
    return False


def _fresh_item(
    key: str,
    data: Any,
    recorder: Recorder | None,
    *,
    partial: bool = False,
    exchange_index: int | None = None,
) -> RunItem:
    """One freshly fetched item, linked structurally to its HTTP exchange."""
    http_id: int | None = None
    if recorder is not None:
        if exchange_index is not None and 0 <= exchange_index < len(recorder.pending):
            http_id = exchange_index
        else:
            for position, exchange in enumerate(recorder.pending):
                if _matches_exchange(key, exchange):
                    http_id = position
                    break
            if http_id is None and recorder.pending:
                http_id = len(recorder.pending) - 1
    return RunItem(
        key=key,
        data=data,
        fetched_at=datetime.now(UTC),
        from_cache=False,
        http_id=http_id,
        partial=partial,
    )


def _exchange_view(exchange: PendingExchange, stored_id: int) -> HttpExchange:
    return HttpExchange(
        id=stored_id,
        body_url=f"/api/http/{stored_id}",
        method=exchange.method,
        url=exchange.url,
        status=exchange.status,
        content_type=exchange.content_type,
        size=exchange.size,
        duration_ms=exchange.duration_ms,
        fetched_at=exchange.fetched_at,
    )
