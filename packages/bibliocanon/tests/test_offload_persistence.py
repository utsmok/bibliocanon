"""Tests for offloaded persistence, fusion, and lock-free response preparation."""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from bibliofabric import BaseApiClient
from bibliofabric.crossref import CrossrefClient, CrossrefSettings
from bibliofabric.doi import DoiClient, DoiSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings

import bibliocanon.store as store_mod
from bibliocanon import Canon, EntityKind, Pid, Store
from bibliocanon.harvest import OaiSettings, harvest
from bibliocanon.resolver import Ask, Resolver

FIXTURES = Path(__file__).parent / "fixtures" / "work"
OAI_FIXTURES = FIXTURES / "oai"
ENDPOINT = "https://example.org/oai"


class _TrackingLock:
    """Wrap a threading.RLock and track whether the current thread holds it."""

    def __init__(self, inner: threading.RLock) -> None:
        self._inner = inner
        self._depth = 0
        self.acquisitions = 0

    @property
    def held(self) -> bool:
        return self._depth > 0

    def __enter__(self) -> _TrackingLock:
        self._inner.__enter__()
        self._depth += 1
        self.acquisitions += 1
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self._depth -= 1
        self._inner.__exit__(exc_type, exc_val, exc_tb)


def test_store_add_response_prepares_before_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """zlib.compress, hashlib.sha256, and sanitize_url run before Store._lock."""
    events: list[tuple[str, bool]] = []
    path = tmp_path / "lock_order.sqlite"
    with Store(path) as store:
        tracker = _TrackingLock(store._lock)
        monkeypatch.setattr(store, "_lock", tracker)

        orig_compress = zlib.compress
        orig_sha256 = hashlib.sha256
        orig_sanitize = store_mod.sanitize_url

        def tracked_compress(data: bytes, *args: Any, **kwargs: Any) -> bytes:
            events.append(("compress", tracker.held))
            return orig_compress(data, *args, **kwargs)

        def tracked_sha256(data: bytes = b"") -> Any:
            events.append(("sha256", tracker.held))
            return orig_sha256(data)

        def tracked_sanitize(url: str) -> str:
            events.append(("sanitize_url", tracker.held))
            return orig_sanitize(url)

        monkeypatch.setattr(store_mod.zlib, "compress", tracked_compress)
        monkeypatch.setattr(store_mod.hashlib, "sha256", tracked_sha256)
        monkeypatch.setattr(store_mod, "sanitize_url", tracked_sanitize)

        payload = b'{"status":"ok","items":[1,2,3]}' * 64
        req = httpx.Request("GET", "https://api.example.org/works?api_key=secret-token")
        resp = httpx.Response(
            200,
            content=payload,
            headers={"content-type": "application/json"},
            request=req,
        )
        rid = store.add_response("crossref", resp)

        assert ("sanitize_url", False) in events
        assert ("compress", False) in events
        assert ("sha256", False) in events
        assert all(not held for _, held in events)
        assert tracker.acquisitions >= 1

        meta = store.response_meta(rid)
        assert store.response_body(rid) == payload
        assert meta.size == len(payload)
        assert meta.sha256 == orig_sha256(payload).hexdigest()
        assert "secret-token" not in meta.url
        row = store._db.execute(
            "SELECT compressed, size, sha256 FROM responses WHERE id = ?", (rid,)
        ).fetchone()
        assert row == (1, len(payload), orig_sha256(payload).hexdigest())

        empty = httpx.Response(204, content=b"", request=req)
        empty_id = store.add_response("crossref", empty)
        empty_row = store._db.execute(
            "SELECT compressed, size, sha256 FROM responses WHERE id = ?", (empty_id,)
        ).fetchone()
        assert empty_row == (0, 0, orig_sha256(b"").hexdigest())


def _crossref_client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> CrossrefClient:
    client = CrossrefClient(
        settings=CrossrefSettings(
            _env_file=None,
            mailto=None,
            plus_token=None,
            max_requests_per_second=1_000_000.0,
            max_concurrency=16,
            max_retries=0,
            timeout=10.0,
        )
    )
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=str(client._http_client.base_url),
    )
    return client


def _openalex_client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> OpenAlexClient:
    client = OpenAlexClient(
        settings=OpenAlexSettings(
            _env_file=None,
            api_key=None,
            max_requests_per_second=1_000_000.0,
            max_concurrency=16,
            max_retries=0,
            timeout=10.0,
        )
    )
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=str(client._http_client.base_url),
    )
    return client


def _doi_client(handler: Callable[[httpx.Request], httpx.Response]) -> DoiClient:
    client = DoiClient(
        settings=DoiSettings(
            _env_file=None,
            user_agent=None,
            max_requests_per_second=1_000_000.0,
            rate_limits={},
            max_concurrency=16,
            max_retries=0,
            timeout=10.0,
        )
    )
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=str(client._http_client.base_url),
    )
    return client


def _oai_client(handler: Callable[[httpx.Request], httpx.Response]) -> BaseApiClient:
    client = BaseApiClient(
        base_url=ENDPOINT,
        settings=OaiSettings(
            _env_file=None,
            follow_redirects=True,
            max_requests_per_second=1_000_000.0,
            max_retries=0,
        ),
    )
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=ENDPOINT,
        follow_redirects=True,
    )
    return client


async def _measure_event_loop_lag(coro: Any) -> tuple[Any, float]:
    """Run ``coro`` while a 10ms probe task measures maximum event-loop tick lag."""
    max_lag_ms = 0.0
    stop = False

    async def probe() -> None:
        nonlocal max_lag_ms
        interval = 0.01
        while not stop:
            t0 = time.perf_counter()
            await asyncio.sleep(interval)
            lag_ms = max(0.0, (time.perf_counter() - t0 - interval) * 1000.0)
            max_lag_ms = max(max_lag_ms, lag_ms)

    probe_task = asyncio.create_task(probe())
    await asyncio.sleep(0.02)
    try:
        result = await coro
    finally:
        stop = True
        await probe_task
    return result, max_lag_ms


async def test_resolver_round_offload_keeps_event_loop_responsive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Multi-source resolve round stays off the event loop and emits asks on it."""
    loop_thread = threading.get_ident()
    template = json.loads(
        (FIXTURES / "crossref" / "adma-funders-jats-abstract.json").read_text()
    )
    pids = [Pid(scheme="doi", value=f"10.9999/lag.{i}") for i in range(40)]
    items_by_doi: dict[str, dict[str, Any]] = {}
    for idx, pid in enumerate(pids):
        msg = dict(template["message"])
        msg["DOI"] = pid.value
        msg["title"] = [f"Lag regression work #{idx}"]
        items_by_doi[pid.value] = msg

    def crossref_handler(request: httpx.Request) -> httpx.Response:
        parsed = urlparse(str(request.url))
        qs = parse_qs(parsed.query)
        dois = [
            part.removeprefix("doi:")
            for part in qs["filter"][0].split(",")
            if part.startswith("doi:")
        ]
        items = [items_by_doi[d] for d in dois if d in items_by_doi]
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "message-type": "work-list",
                "message": {"items": items, "total-results": len(items)},
            },
        )

    def openalex_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": []})

    def doi_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=[{"DOI": pid.value, "RA": "Crossref"} for pid in pids]
        )

    cr = _crossref_client(crossref_handler)
    oa = _openalex_client(openalex_handler)
    dc = _doi_client(doi_handler)

    ask_threads: list[int] = []
    adapt_lock_states: list[bool] = []
    persist_threads: list[int] = []

    def on_ask(ask: Ask) -> None:
        ask_threads.append(threading.get_ident())

    try:
        with Store(tmp_path / "resolve_lag.sqlite") as store:
            tracker = _TrackingLock(store._lock)
            monkeypatch.setattr(store, "_lock", tracker)

            resolver = Resolver(
                EntityKind.WORK,
                sources=["crossref", "openalex"],
                store=store,
                rounds=1,
                on_ask=on_ask,
                clients={"crossref": cr, "openalex": oa, "doi.org": dc},
            )
            orig_adapt = resolver._adapt
            orig_persist_round = resolver._persist_round

            def tracked_adapt(*args: Any, **kwargs: Any) -> Any:
                adapt_lock_states.append(tracker.held)
                return orig_adapt(*args, **kwargs)

            def tracked_persist_round(*args: Any, **kwargs: Any) -> Any:
                persist_threads.append(threading.get_ident())
                return orig_persist_round(*args, **kwargs)

            monkeypatch.setattr(resolver, "_adapt", tracked_adapt)
            monkeypatch.setattr(resolver, "_persist_round", tracked_persist_round)

            results, max_lag_ms = await _measure_event_loop_lag(resolver.resolve(pids))

            assert len(results) == len(pids)
            assert all(res.entity is not None for res in results)
            assert ask_threads and all(tid == loop_thread for tid in ask_threads)
            assert persist_threads and all(
                tid != loop_thread for tid in persist_threads
            )
            assert adapt_lock_states and all(not held for held in adapt_lock_states)
            assert max_lag_ms < 100.0
    finally:
        await cr.aclose()
        await oa.aclose()
        await dc.aclose()


async def test_harvest_page_flush_offload_keeps_event_loop_responsive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Harvest page flushes run on a worker thread and keep event-loop lag low."""
    loop_thread = threading.get_ident()
    identify_xml = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page_xml = (OAI_FIXTURES / "hal-record.xml").read_text()
    flush_threads: list[int] = []

    def oai_handler(request: httpx.Request) -> httpx.Response:
        if "Identify" in str(request.url):
            return httpx.Response(200, text=identify_xml)
        return httpx.Response(200, text=page_xml)

    oai = _oai_client(oai_handler)
    try:
        with Store(tmp_path / "harvest_lag.sqlite") as store:
            orig_add_prepared = store.add_prepared_responses

            def tracked_add_prepared(*args: Any, **kwargs: Any) -> list[int]:
                flush_threads.append(threading.get_ident())
                return orig_add_prepared(*args, **kwargs)

            monkeypatch.setattr(store, "add_prepared_responses", tracked_add_prepared)

            records, harvest_max_lag_ms = await _measure_event_loop_lag(
                harvest(ENDPOINT, store=store, client=oai)
            )

            assert records
            assert flush_threads and all(tid != loop_thread for tid in flush_threads)
            assert store.stats()["responses"] == 2
            assert harvest_max_lag_ms < 50.0
    finally:
        await oai.aclose()


async def test_canon_harvest_without_enrich_offloads_store_and_fuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Canon.harvest(enrich=False) offloads store.add_records and fuse via to_thread."""
    loop_thread = threading.get_ident()
    identify_xml = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page_xml = (OAI_FIXTURES / "hal-record.xml").read_text()

    def oai_handler(request: httpx.Request) -> httpx.Response:
        if "Identify" in str(request.url):
            return httpx.Response(200, text=identify_xml)
        return httpx.Response(200, text=page_xml)

    oai = _oai_client(oai_handler)
    add_records_threads: list[int] = []
    try:
        with Store(tmp_path / "canon_harvest.sqlite") as store:
            orig_add_records = store.add_records

            def tracked_add_records(*args: Any, **kwargs: Any) -> None:
                add_records_threads.append(threading.get_ident())
                orig_add_records(*args, **kwargs)

            monkeypatch.setattr(store, "add_records", tracked_add_records)
            async with Canon(store=store, clients={"oai": oai}) as canon:
                entities = await canon.harvest(ENDPOINT, enrich=False)

            assert entities
            assert add_records_threads and all(
                tid != loop_thread for tid in add_records_threads
            )
    finally:
        await oai.aclose()


async def test_resolver_round_rolls_back_atomically_on_persistence_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure inside Store.transaction rolls back responses, asks, and records."""
    payload = json.loads(
        (FIXTURES / "crossref" / "adma-funders-jats-abstract.json").read_text()
    )
    doi = "10.1002/adma.201806590"

    def crossref_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    def doi_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{"DOI": doi, "RA": "Crossref"}])

    cr = _crossref_client(crossref_handler)
    dc = _doi_client(doi_handler)
    asks_emitted: list[Ask] = []
    try:
        with Store(tmp_path / "rollback.sqlite") as store:

            def boom(*args: Any, **kwargs: Any) -> None:
                raise RuntimeError("simulated disk error")

            monkeypatch.setattr(store, "add_records", boom)
            resolver = Resolver(
                EntityKind.WORK,
                sources=["crossref"],
                store=store,
                rounds=1,
                on_ask=asks_emitted.append,
                clients={"crossref": cr, "doi.org": dc},
            )
            with pytest.raises(RuntimeError, match="simulated disk error"):
                await resolver.resolve([Pid(scheme="doi", value=doi)])

            assert asks_emitted == []
            assert store.stats()["responses"] == 0
            assert store.stats()["asks"] == 0
            assert store.stats()["records"] == 0
            assert not store._db.in_transaction
    finally:
        await cr.aclose()
        await dc.aclose()
