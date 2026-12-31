"""Resolve identifiers into fused entities by asking every source concurrently.

The resolver asks in rounds. Round one asks each source for the requested
identifiers it can look up. Later rounds ask for the identifiers that the
first answers added to the same cluster, so an ORCID found on an OpenAlex
author record also brings that person's ISNI to Wikidata, and the ROR record
of a funder brings its Funder Registry DOI to Crossref.

A failing source degrades a result and never fails the call: in the lab
trial Europe PMC answered 53 of 74 requests with HTTP 503, and a revoked
Semantic Scholar key drew HTTP 403 on every request.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AsyncExitStack, nullcontext, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import unquote

import httpx
from bibliofabric import BaseApiClient
from bibliofabric.doi import DoiClient
from pydantic import BaseModel, Field

from .failures import SourceFailure
from .fusion import fuse_cluster
from .identity import cluster
from .model import EntityKind, Pid
from .record import AnyEntity, SourceRecord
from .rules import FusionPolicy
from .sources import Fetched, SourceSpec, specs_for
from .store import Store, StoredAsk

logger = logging.getLogger(__name__)

_AGENCY_ATTEMPTS = 3
"""Tries the doi.org agency lookup gets before every source is asked."""
_AGENCY_BACKOFF = 0.1
"""Seconds between agency lookup retries; each retry waits twice as long."""


async def _agencies_of(client: Any, dois: list[str], timeout: float) -> list[Any]:
    """The registration agencies of ``dois`` from a DoiClient-like ``client``."""
    return await asyncio.wait_for(client.agencies(dois), timeout)


type ClientLike = BaseApiClient | Callable[[], BaseApiClient]
"""One source's client: a built instance the caller owns, or a zero-arg
factory the resolver builds and closes after each ask, like its default."""


class Ask(BaseModel):
    """One source being asked for identifiers in one expansion round."""

    round: int
    """The 1-based expansion round the ask belongs to."""
    source: str
    pids: list[Pid]
    """The identifiers the source was asked about."""
    found: dict[str, list[str]]
    """A pid as ``scheme:value`` mapped to the record keys ``source:record_id`` that answered it."""
    not_found: list[Pid]
    failures: list[SourceFailure]
    started_at: datetime
    duration_ms: int
    cached: bool = False
    """Whether the answers came from the store, with no HTTP request."""
    response_ids: list[int] = Field(default_factory=list)
    """Row ids of the stored HTTP responses of this ask."""
    identifier_used: dict[str, str] = Field(default_factory=dict)
    """A pid as ``scheme:value`` mapped to the identifier the source reached
    it through, as a DOI answered through its PMCID; empty when every pid
    was asked for directly."""


class Resolution(BaseModel):
    """The fused entity for one requested identifier, with what each source did."""

    query: Pid
    entity: AnyEntity | None
    """``None`` when no source had a record for the identifier."""
    sources_answered: list[str]
    """Sources that answered for this identifier, with a record or with "not found"."""
    failures: list[SourceFailure]
    routing: Literal["agency", "all-sources"] = "agency"
    """Whether DOIs were routed by registration agency (``agency``) or, after
    the doi.org lookup failed, every source was asked (``all-sources``)."""
    routing_error: str | None = None
    """The agency lookup error behind ``routing="all-sources"``."""
    asks: list[Ask] = Field(default_factory=list)
    """The asks that involved an identifier of the resolved entity (or of the query)."""


@dataclass
class _RunState:
    """Per-call mutable state so concurrent runs on one Resolver don't collide."""

    asks: list[Ask] = field(default_factory=list)
    routing: Literal["agency", "all-sources"] = "agency"
    routing_error: str | None = None


@dataclass(slots=True)
class _TrieNode:
    """One node in a character prefix trie used to compile multi-needle regexes."""

    children: dict[str, _TrieNode] = field(default_factory=dict)
    is_end: bool = False


def _render_trie(root: _TrieNode) -> str:
    """Render a prefix trie into a greedy regex matching the longest needle."""
    rendered: dict[int, str] = {}
    stack: list[tuple[_TrieNode, bool]] = [(root, False)]
    while stack:
        orig, expanded = stack.pop()
        node = orig
        prefix_parts: list[str] = []
        while not node.is_end and len(node.children) == 1:
            ch, node = next(iter(node.children.items()))
            prefix_parts.append(re.escape(ch))
        prefix = "".join(prefix_parts)
        if not node.children:
            rendered[id(orig)] = prefix
            continue
        if len(node.children) > 1 and all(
            not child.children and child.is_end for child in node.children.values()
        ):
            chars = "".join(re.escape(ch) for ch in sorted(node.children))
            suffix = f"[{chars}]?" if node.is_end else f"[{chars}]"
            rendered[id(orig)] = f"{prefix}{suffix}"
            continue
        if not expanded:
            stack.append((orig, True))
            for _, child in sorted(node.children.items(), reverse=True):
                stack.append((child, False))
            continue
        parts = [
            f"{re.escape(ch)}{rendered[id(child)]}"
            for ch, child in sorted(node.children.items())
        ]
        if len(parts) == 1:
            alt = f"(?:{parts[0]})?" if node.is_end else parts[0]
        else:
            joined = "|".join(parts)
            alt = f"(?:{joined})?" if node.is_end else f"(?:{joined})"
        rendered[id(orig)] = f"{prefix}{alt}"
    return rendered[id(root)]


def _compile_needle_matcher(
    needles: set[str],
) -> tuple[re.Pattern[str], dict[str, tuple[str, ...]]]:
    """Compile a multi-pattern regex that finds all (including overlapping) needles."""
    root = _TrieNode()
    for needle in needles:
        node = root
        for ch in needle:
            node = node.children.setdefault(ch, _TrieNode())
        node.is_end = True

    prefixes: dict[str, tuple[str, ...]] = {}
    for needle in needles:
        node = root
        found: list[str] = []
        for idx, ch in enumerate(needle, 1):
            node = node.children[ch]
            if node.is_end:
                found.append(needle[:idx])
        prefixes[needle] = tuple(found)

    pattern = re.compile(f"(?=({_render_trie(root)}))")
    return pattern, prefixes


class _Capture:
    """Buffers the responses of one source's client until the round flushes them."""

    def __init__(self, source: str, store: Store | None) -> None:
        self.source = source
        self.store = store
        self.responses: list[httpx.Response] = []
        self.ids: list[int] = []
        self.bodies: list[tuple[int, str]] = []
        self.urls: list[tuple[int, str]] = []
        self._matches: dict[str, int | None] = {}

    def __call__(self, response: httpx.Response) -> None:
        if self.store is None:
            return
        self.responses.append(response)

    def flush(self, pids: Iterable[Pid] | None = None) -> None:
        """Insert buffered responses into the store and index their bodies and URLs.

        When ``pids`` is provided, each response is stream-matched against the
        requested identifier values once and its body text is discarded
        immediately. Without ``pids``, bodies and URLs are retained for ad-hoc
        lookups.
        """
        if self.store is None:
            return
        if pids is not None:
            needles = {needle for pid in pids if (needle := pid.value.lower())}
            matcher: re.Pattern[str] | None = None
            prefixes: dict[str, tuple[str, ...]] = {}
            if needles and self.responses:
                matcher, prefixes = _compile_needle_matcher(needles)
            total = len(needles)
            body_hits: dict[str, int] = {}
            url_hits: dict[str, int] = {}
            for response in self.responses:
                response_id = self.store.add_response(
                    self.source, response, commit=False
                )
                self.ids.append(response_id)
                if matcher is None or len(body_hits) == total:
                    continue
                if len(url_hits) < total:
                    url_text = unquote(str(response.request.url)).lower()
                    for match in matcher.finditer(url_text):
                        for needle in prefixes[match.group(1)]:
                            if needle not in url_hits:
                                url_hits[needle] = response_id
                if response.is_success:
                    with suppress(httpx.ResponseNotRead):
                        body_text = response.text.lower()
                        for match in matcher.finditer(body_text):
                            for needle in prefixes[match.group(1)]:
                                if needle not in body_hits:
                                    body_hits[needle] = response_id
            for needle in needles:
                self._matches[needle] = body_hits.get(needle, url_hits.get(needle))
            self.responses.clear()
            return

        if self.responses:
            self._matches.clear()
        for response in self.responses:
            response_id = self.store.add_response(self.source, response, commit=False)
            self.ids.append(response_id)
            self.urls.append((response_id, unquote(str(response.request.url)).lower()))
            if response.is_success:
                with suppress(httpx.ResponseNotRead):
                    self.bodies.append((response_id, response.text.lower()))
        self.responses.clear()

    def response_for(self, pid: Pid) -> int | None:
        """Return the id of the first response matching ``pid`` by body, then URL."""
        needle = pid.value.lower()
        if not needle:
            return None
        if needle in self._matches:
            return self._matches[needle]
        by_body = next((rid for rid, body in self.bodies if needle in body), None)
        found = (
            by_body
            if by_body is not None
            else next((rid for rid, url in self.urls if needle in url), None)
        )
        self._matches[needle] = found
        return found

    def response_ids_for(self, pid: Pid) -> list[int]:
        """The response ids to attach to one pid's ask row: the response that
        answered it, or every response of the source when neither body nor URL names it."""
        found = self.response_for(pid)
        return [found] if found is not None else list(self.ids)


class Resolver:
    """Ask several sources for identifiers of one entity kind, cluster, and fuse.

    With a :class:`~bibliocanon.store.Store`, every HTTP body and every
    record is stored, and :meth:`Store.fuse` can rebuild the entities later
    without network access.

    ``clients`` maps a source name to a ready client or a zero-arg factory,
    so a caller can use a per-user API key, attach response listeners, or
    share one paced client between runs; the name ``doi.org`` swaps in the
    client of the registration-agency lookup. The resolver never closes an
    injected client; factory-built and default clients are built per ask
    and closed, as before.
    """

    def __init__(
        self,
        kind: EntityKind,
        *,
        sources: Sequence[str] | None = None,
        store: Store | None = None,
        policy: FusionPolicy | None = None,
        timeout: float = 120.0,
        rounds: int = 2,
        route_by_agency: bool = True,
        on_ask: Callable[[Ask], None] | None = None,
        max_age: timedelta | None = None,
        clients: Mapping[str, ClientLike] | None = None,
    ) -> None:
        self.kind = kind
        self._specs = specs_for(kind, sources)
        self._store = store
        self._policy = policy or FusionPolicy()
        self._timeout = timeout
        self._rounds = rounds
        self._route_by_agency = route_by_agency
        self._on_ask = on_ask
        self._max_age = max_age
        self._clients = dict(clients) if clients else {}

    async def _agencies(self, pids: list[Pid], state: _RunState) -> dict[Pid, str]:
        dois = [pid for pid in pids if pid.scheme == "doi"]
        if (
            not dois
            or not self._route_by_agency
            or all(spec.agencies is None for spec in self._specs)
        ):
            return {}
        answers: list[Any] = []
        error: Exception | None = None
        values = [pid.value for pid in dois]
        entry = self._clients.get("doi.org")

        async def lookup() -> list[Any]:
            async with AsyncExitStack() as stack:
                if isinstance(entry, BaseApiClient):
                    client = entry
                else:
                    client = await stack.enter_async_context(
                        entry() if entry is not None else DoiClient()
                    )
                return await _agencies_of(client, values, self._timeout)

        for attempt in range(1, _AGENCY_ATTEMPTS + 1):
            try:
                answers = await lookup()
                error = None
                break
            except Exception as err:  # noqa: BLE001
                error = err
                if attempt < _AGENCY_ATTEMPTS:
                    await asyncio.sleep(_AGENCY_BACKOFF * attempt)
        if error is not None:
            message = str(error)[:500]
            logger.warning(
                "DOI agency lookup failed after %d attempts, asking every source: %s",
                _AGENCY_ATTEMPTS,
                message,
            )
            state.routing = "all-sources"
            state.routing_error = message
            return {}
        agencies: dict[Pid, str] = {}
        for answer in answers:
            pid = Pid.of("doi", answer.doi)
            if pid is not None and answer.agency is not None:
                agencies[pid] = answer.agency.lower()
        return agencies

    def _wanted(
        self, spec: SourceSpec, pids: list[Pid], agencies: dict[Pid, str]
    ) -> list[Pid]:
        """Identifiers to ask ``spec`` for; a DOI of unknown agency goes to every source."""
        wanted = [pid for pid in pids if spec.wants(pid)]
        if spec.agencies is None:
            return wanted
        allowed = spec.agencies
        return [
            pid for pid in wanted if pid not in agencies or agencies[pid] in allowed
        ]

    async def _ask(
        self, spec: SourceSpec, pids: list[Pid]
    ) -> tuple[Fetched, _Capture, datetime, int]:
        capture = _Capture(spec.name, self._store)
        started_at = datetime.now(UTC)
        if not pids:
            return Fetched(), capture, started_at, 0
        try:
            async with AsyncExitStack() as stack:
                entry = self._clients.get(spec.name)
                if isinstance(entry, BaseApiClient):
                    client = entry  # the caller owns it and closes it
                else:
                    client = await stack.enter_async_context(
                        entry() if entry is not None else spec.client()
                    )
                client.add_response_listener(capture)
                try:
                    # The timeout limits each request inside the fetch, so one
                    # slow request fails its own ids, never the whole ask.
                    fetched = await spec.fetch(client, pids, self._timeout)
                finally:
                    # An injected client lives across asks; without the
                    # removal the next ask captures every response twice.
                    client.remove_response_listener(capture)
        except Exception as error:  # noqa: BLE001
            fetched = Fetched(errors=dict.fromkeys(pids, error))
        duration_ms = int((datetime.now(UTC) - started_at).total_seconds() * 1000)
        return fetched, capture, started_at, duration_ms

    def _cached(self, spec: SourceSpec, pids: list[Pid]) -> dict[Pid, StoredAsk]:
        """Stored asks of ``spec`` young enough to reuse; failed asks never count."""
        if self._store is None or self._max_age is None or not pids:
            return {}
        now = datetime.now(UTC)
        cached: dict[Pid, StoredAsk] = {}
        for pid in pids:
            stored = self._store.latest_ask(
                spec.name, pid.scheme, pid.value, entity=str(self.kind)
            )
            if (
                stored is not None
                and stored.outcome != "failed"
                and now - stored.asked_at < self._max_age
            ):
                cached[pid] = stored
        return cached

    def _cached_ask(
        self, spec: SourceSpec, round_no: int, cached: dict[Pid, StoredAsk]
    ) -> Ask:
        """The Ask for the planned pids that reuse stored answers."""
        found: dict[str, list[str]] = {}
        not_found: list[Pid] = []
        response_ids: list[int] = []
        identifier_used: dict[str, str] = {}
        for pid, stored in cached.items():
            if stored.outcome == "found":
                found[f"{pid.scheme}:{pid.value}"] = [
                    f"{source}:{record_id}"
                    for source, _, record_id in stored.record_keys
                ]
            else:
                not_found.append(pid)
            response_ids += [
                rid for rid in stored.response_ids if rid not in response_ids
            ]
            identifier_used.update(stored.identifier_used)
        return Ask(
            round=round_no,
            source=spec.name,
            pids=list(cached),
            found=found,
            not_found=not_found,
            failures=[
                failure for stored in cached.values() for failure in stored.failures
            ],
            started_at=datetime.now(UTC),
            duration_ms=0,
            cached=True,
            response_ids=response_ids,
            identifier_used=identifier_used,
        )

    async def _round(
        self,
        pids: list[Pid],
        asked: dict[str, set[Pid]],
        records: list[SourceRecord],
        failures: dict[Pid, list[SourceFailure]],
        answered: dict[Pid, list[str]],
        round_no: int,
        state: _RunState,
        initial_records: Sequence[SourceRecord] = (),
    ) -> None:
        plan = {
            spec.name: [
                pid for pid in pids if spec.wants(pid) and pid not in asked[spec.name]
            ]
            for spec in self._specs
        }
        # Store reads and writes run on worker threads: another resolve may hold
        # the store lock, and waiting for it must not stop the event loop.
        cached_plans = await asyncio.to_thread(
            lambda: {
                spec.name: self._cached(spec, plan[spec.name]) for spec in self._specs
            }
        )
        candidates = {
            spec.name: [
                pid for pid in plan[spec.name] if pid not in cached_plans[spec.name]
            ]
            for spec in self._specs
        }
        agencies = await self._agencies(
            [pid for pids_ in candidates.values() for pid in pids_],
            state,
        )
        fresh_plans = {
            spec.name: self._wanted(spec, candidates[spec.name], agencies)
            for spec in self._specs
        }
        outcomes = await asyncio.gather(
            *(self._ask(spec, fresh_plans[spec.name]) for spec in self._specs)
        )
        # One thread runs the whole round, so its transaction commits or rolls
        # back as a whole, also when this task is cancelled meanwhile.
        round_asks = await asyncio.to_thread(
            self._persist_round,
            fresh_plans,
            cached_plans,
            outcomes,
            asked,
            records,
            failures,
            answered,
            round_no,
            initial_records,
        )
        for ask in round_asks:
            self._record_ask(ask, state)

    def _persist_round(
        self,
        fresh_plans: dict[str, list[Pid]],
        cached_plans: dict[str, dict[Pid, StoredAsk]],
        outcomes: Sequence[tuple[Fetched, _Capture, datetime, int]],
        asked: dict[str, set[Pid]],
        records: list[SourceRecord],
        failures: dict[Pid, list[SourceFailure]],
        answered: dict[Pid, list[str]],
        round_no: int,
        initial_records: Sequence[SourceRecord],
    ) -> list[Ask]:
        """Adapt the answers of one round and store them in one transaction."""
        fetched_at = datetime.now(UTC)
        seen = {record.key for record in records}
        new_records = list(initial_records)
        round_asks: list[Ask] = []
        with self._store.transaction() if self._store is not None else nullcontext():
            for spec, (_, capture, _, _) in zip(self._specs, outcomes, strict=True):
                capture.flush(fresh_plans[spec.name])
            for spec, (fetched, capture, started_at, duration_ms) in zip(
                self._specs, outcomes, strict=True
            ):
                fresh = fresh_plans[spec.name]
                found: dict[str, list[str]] = {}
                ask_failures: list[SourceFailure] = []
                ask_not_found: list[Pid] = []
                identifier_used: dict[str, str] = {}
                for pid in fresh:
                    asked[spec.name].add(pid)
                    pid_failures: list[SourceFailure] = []
                    used = (
                        {str(pid): str(fetched.routed[pid])}
                        if pid in fetched.routed
                        else {}
                    )
                    identifier_used.update(used)
                    error = fetched.errors.get(pid)
                    if error is not None:
                        failure = SourceFailure.of(spec.name, error)
                        failures.setdefault(pid, []).append(failure)
                        ask_failures.append(failure)
                        pid_failures.append(failure)
                        self._persist(
                            spec,
                            pid,
                            "failed",
                            [],
                            capture.ids,
                            started_at,
                            pid_failures,
                            identifier_used=used,
                        )
                        continue
                    for note in fetched.warnings.get(pid, []):
                        # The source answered, but part of its answer failed:
                        # its records stay, and the note names the broken part.
                        failure = SourceFailure.of(spec.name, note)
                        failures.setdefault(pid, []).append(failure)
                        ask_failures.append(failure)
                        pid_failures.append(failure)
                    answered.setdefault(pid, []).append(spec.name)
                    triples: list[tuple[str, str, str]] = []
                    adapted_failed = False
                    for model in fetched.found.get(pid, []):
                        record = self._adapt(
                            spec, model, fetched_at, capture.response_for(pid)
                        )
                        if isinstance(record, SourceFailure):
                            failures.setdefault(pid, []).append(record)
                            ask_failures.append(record)
                            pid_failures.append(record)
                            adapted_failed = True
                        elif record.kind is self.kind:
                            triples.append(
                                (record.source, str(record.kind), record.record_id)
                            )
                            if record.key not in seen:
                                seen.add(record.key)
                                records.append(record)
                                new_records.append(record)
                    if triples:
                        found[f"{pid.scheme}:{pid.value}"] = [
                            f"{source}:{record_id}" for source, _, record_id in triples
                        ]
                        self._persist(
                            spec,
                            pid,
                            "found",
                            triples,
                            capture.response_ids_for(pid),
                            started_at,
                            pid_failures,
                            identifier_used=used,
                        )
                    elif adapted_failed:
                        # The source answered, but its adapter broke; a retry may
                        # succeed, so this is a failure, never a cached absence.
                        self._persist(
                            spec,
                            pid,
                            "failed",
                            [],
                            capture.ids,
                            started_at,
                            pid_failures,
                            identifier_used=used,
                        )
                    else:
                        ask_not_found.append(pid)
                        self._persist(
                            spec,
                            pid,
                            "not_found",
                            [],
                            capture.response_ids_for(pid),
                            started_at,
                            pid_failures,
                            identifier_used=used,
                        )
                if fresh or capture.ids:
                    round_asks.append(
                        Ask(
                            round=round_no,
                            source=spec.name,
                            pids=fresh,
                            found=found,
                            not_found=ask_not_found,
                            failures=ask_failures,
                            started_at=started_at,
                            duration_ms=duration_ms,
                            response_ids=list(capture.ids),
                            identifier_used=identifier_used,
                        )
                    )
                if cached_plans[spec.name]:
                    round_asks.append(
                        self._cached_ask(spec, round_no, cached_plans[spec.name])
                    )
                    self._apply_cached(
                        spec,
                        cached_plans[spec.name],
                        asked,
                        records,
                        answered,
                        seen,
                        failures,
                    )
            if self._store is not None and new_records:
                self._store.add_records(new_records, commit=False)
        return round_asks

    def _record_ask(self, ask: Ask, state: _RunState) -> None:
        """Publish a finished ask to the callback and the trace."""
        state.asks.append(ask)
        if self._on_ask is not None:
            self._on_ask(ask)

    def _persist(
        self,
        spec: SourceSpec,
        pid: Pid,
        outcome: str,
        record_keys: list[tuple[str, str, str]],
        response_ids: list[int],
        asked_at: datetime,
        failures: list[SourceFailure],
        identifier_used: dict[str, str],
    ) -> None:
        """Store the outcome of one fresh ask of ``spec`` for ``pid``, with
        the failures the ask carried and the identifier it reached ``pid``
        through.

        The row is written without committing: the caller's round transaction
        commits it together with the responses and records it names.
        """
        if self._store is None:
            return
        self._store.add_ask(
            source=spec.name,
            entity=str(self.kind),
            scheme=pid.scheme,
            value=pid.value,
            outcome=outcome,
            record_keys=record_keys,
            response_ids=list(response_ids),
            asked_at=asked_at,
            failures=failures,
            identifier_used=identifier_used,
            commit=False,
        )

    def _apply_cached(
        self,
        spec: SourceSpec,
        cached: dict[Pid, StoredAsk],
        asked: dict[str, set[Pid]],
        records: list[SourceRecord],
        answered: dict[Pid, list[str]],
        seen: set[str],
        failures: dict[Pid, list[SourceFailure]],
    ) -> None:
        """Reuse stored outcomes: load the records they named, and replay the
        failures the stored asks carried."""
        keys = [
            (source, kind, record_id)
            for stored in cached.values()
            if stored.outcome == "found"
            for source, kind, record_id in stored.record_keys
        ]
        if self._store is not None and keys:
            loaded = self._store.records_by_keys(
                (source, EntityKind(kind), record_id)
                for source, kind, record_id in keys
            )
            for record in loaded:
                if record.kind is self.kind and record.key not in seen:
                    seen.add(record.key)
                    records.append(record)
        for pid, stored in cached.items():
            asked[spec.name].add(pid)
            answered.setdefault(pid, []).append(spec.name)
            failures.setdefault(pid, []).extend(stored.failures)

    async def _collect(
        self, requested: list[Pid], records: list[SourceRecord]
    ) -> tuple[dict[Pid, list[SourceFailure]], dict[Pid, list[str]], _RunState]:
        asked: dict[str, set[Pid]] = {spec.name: set() for spec in self._specs}
        failures: dict[Pid, list[SourceFailure]] = {}
        answered: dict[Pid, list[str]] = {}
        state = _RunState()
        initial = list(records)
        pending = requested
        ran = False
        for round_no in range(1, self._rounds + 1):
            if not pending:
                break
            ran = True
            await self._round(
                pending,
                asked,
                records,
                failures,
                answered,
                round_no,
                state,
                initial_records=initial if round_no == 1 else (),
            )
            for name, pids in self._revealed(records).items():
                # A source never gets asked again for ids its own records
                # already answered with.
                asked[name] |= pids
            pending = self._expansion(records, requested, asked)
        if not ran and initial and self._store is not None:
            with self._store.transaction():
                self._store.add_records(initial, commit=False)
        return failures, answered, state

    def _revealed(self, records: list[SourceRecord]) -> dict[str, set[Pid]]:
        """Identifiers each source's own records hold, by source name."""
        held: dict[str, set[Pid]] = {spec.name: set() for spec in self._specs}
        for record in records:
            pids = held.get(record.source)
            if pids is not None:
                pids.update(record.same_pids())
        return held

    async def enrich(self, records: Iterable[SourceRecord]) -> list[AnyEntity]:
        """Ask the sources for the identifiers of ``records`` and fuse everything.

        Use this for records you already hold, such as an OAI-PMH harvest:
        every record ends up in one fused entity, whether or not a source
        knew it.
        """
        held = [record for record in records if record.kind is self.kind]
        requested = list(
            dict.fromkeys(pid for record in held for pid in record.same_pids())
        )
        collected = list(held)
        await self._collect(requested, collected)
        return await asyncio.to_thread(
            lambda: [fuse_cluster(group, self._policy) for group in cluster(collected)]
        )

    async def resolve(self, ids: Iterable[Pid]) -> list[Resolution]:
        """Return one :class:`Resolution` per distinct requested identifier, in input order."""
        requested = list(dict.fromkeys(ids))
        records: list[SourceRecord] = []
        failures, answered, state = await self._collect(requested, records)
        return await asyncio.to_thread(
            self._resolutions, requested, records, failures, answered, state
        )

    def _resolutions(
        self,
        requested: list[Pid],
        records: list[SourceRecord],
        failures: dict[Pid, list[SourceFailure]],
        answered: dict[Pid, list[str]],
        state: _RunState,
    ) -> list[Resolution]:
        """Cluster and fuse ``records`` into one result per requested identifier."""
        entities: dict[Pid, AnyEntity] = {}
        for group in cluster(records):
            entity = fuse_cluster(group, self._policy)
            for pid in group.identifiers:
                entities.setdefault(pid, entity)
        results = []
        for pid in requested:
            entity = entities.get(pid)
            asked_pids = (
                [pid, *(p for p in entity.identifiers if p != pid)] if entity else [pid]
            )
            results.append(
                Resolution(
                    query=pid,
                    entity=entity,
                    sources_answered=list(
                        dict.fromkeys(
                            s for p in asked_pids for s in answered.get(p, [])
                        )
                    ),
                    failures=[f for p in asked_pids for f in failures.get(p, [])],
                    routing=state.routing,
                    routing_error=state.routing_error,
                    asks=[ask for ask in state.asks if set(ask.pids) & set(asked_pids)],
                )
            )
        return results

    def _expansion(
        self,
        records: list[SourceRecord],
        requested: list[Pid],
        asked: dict[str, set[Pid]],
    ) -> list[Pid]:
        """Identifiers in the requested clusters that some source can still look up."""
        wanted = set(requested)
        found: list[Pid] = []
        for group in cluster(records):
            if wanted & set(group.identifiers):
                found.extend(
                    pid
                    for pid in group.identifiers
                    if any(
                        spec.wants(pid) and pid not in asked[spec.name]
                        for spec in self._specs
                    )
                )
        return list(dict.fromkeys(found))

    @staticmethod
    def _adapt(
        spec: SourceSpec, model: Any, fetched_at: datetime, response_id: int | None
    ) -> SourceRecord | SourceFailure:
        try:
            return spec.to_record(model, fetched_at=fetched_at, response_id=response_id)
        except Exception as error:  # noqa: BLE001
            logger.exception("%s adapter failed", spec.name)
            return SourceFailure.of(spec.name, error)


__all__ = ["Ask", "ClientLike", "Resolution", "Resolver", "SourceFailure"]
