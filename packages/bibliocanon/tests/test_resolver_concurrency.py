"""Tests for Stream 2A store/resolver changes: BC-44, BC-10, BC-9, BC-37, BC-40."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest
from bibliofabric.crossref import CrossrefClient, CrossrefSettings
from bibliofabric.doi import DoiClient, DoiSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings

from bibliocanon import EntityKind, Pid, Store
from bibliocanon.model import Link, LinkKind
from bibliocanon.record import SourceRecord
from bibliocanon.resolver import Resolver, _Capture
from bibliocanon.work import WorkFacts

FIXTURES = Path(__file__).parent / "fixtures" / "work"
CROSSREF_DOI = "10.1002/adma.201806590"
SECOND_DOI = "10.1234/second"


def _fixture(path: str) -> dict:
    return json.loads((FIXTURES / path).read_text())


def _crossref_client(handler) -> CrossrefClient:
    settings = CrossrefSettings(
        _env_file=None,
        mailto=None,
        plus_token=None,
        max_requests_per_second=1_000_000.0,
        max_concurrency=8,
        max_retries=0,
        timeout=5.0,
    )
    client = CrossrefClient(settings=settings)
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=str(client._http_client.base_url),
    )
    return client


def _openalex_client(handler) -> OpenAlexClient:
    settings = OpenAlexSettings(
        _env_file=None,
        api_key=None,
        max_requests_per_second=1_000_000.0,
        max_concurrency=8,
        max_retries=0,
        timeout=5.0,
    )
    client = OpenAlexClient(settings=settings)
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=str(client._http_client.base_url),
    )
    return client


def _doi_client(handler) -> DoiClient:
    settings = DoiSettings(
        _env_file=None,
        user_agent=None,
        max_requests_per_second=1_000_000.0,
        rate_limits={},
        max_concurrency=8,
        max_retries=0,
        timeout=5.0,
    )
    client = DoiClient(settings=settings)
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=str(client._http_client.base_url),
    )
    return client


def test_store_transaction_commits_and_rolls_back(tmp_path: Path) -> None:
    path = tmp_path / "tx.sqlite"
    req = httpx.Request("GET", "https://api.example.org/a")
    resp = httpx.Response(200, content=b"{}", request=req)
    with Store(path) as store:
        with store.transaction():
            rid = store.add_response("crossref", resp, commit=False)
            assert store._db.in_transaction
        assert not store._db.in_transaction
        assert store.response_body(rid) == b"{}"

        with pytest.raises(RuntimeError, match="boom"), store.transaction():
            store.add_response("crossref", resp, commit=False)
            raise RuntimeError("boom")
        assert not store._db.in_transaction
        assert store.stats()["responses"] == 1


def test_store_reopen_with_zero_byte_response_does_not_rewrite(tmp_path: Path) -> None:
    path = tmp_path / "reopen.sqlite"
    req = httpx.Request("GET", "https://api.example.org/empty")
    empty = httpx.Response(204, content=b"", request=req)
    with Store(path) as store:
        rid = store.add_response("crossref", empty)
        assert store.response_meta(rid).size == 0

    # Insert a row with size=0 and non-empty body plus a guard trigger:
    # reopening must NOT run the legacy backfill UPDATE.
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO responses (source, method, url, status, content_type,"
            " body, size, compressed, fetched_at)"
            " VALUES ('crossref', 'GET', 'https://x', 200, NULL, ?, 0, 0, ?)",
            (b"abc", datetime(2026, 1, 1, tzinfo=UTC).isoformat()),
        )
        conn.execute(
            "CREATE TRIGGER forbid_responses_update BEFORE UPDATE ON responses"
            " BEGIN SELECT RAISE(ABORT, 'unexpected rewrite'); END"
        )
        conn.commit()

    with Store(path) as store:
        assert store.response_meta(1).size == 0
        assert store.response_meta(2).size == 0
        assert store._db.total_changes == 0


def test_capture_matches_body_then_decoded_url_then_fallback() -> None:
    with Store() as store:
        cap = _Capture("crossref", store)
        resp_404 = httpx.Response(
            404,
            text="Not Found",
            request=httpx.Request(
                "GET", "https://api.crossref.org/works/10.1002%2Fmissing"
            ),
        )
        resp_200 = httpx.Response(
            200,
            json={"message": {"DOI": "10.1002/present"}},
            request=httpx.Request("GET", "https://api.crossref.org/works/other-path"),
        )
        resp_url_200 = httpx.Response(
            200,
            json={"results": []},
            request=httpx.Request(
                "GET", "https://api.openalex.org/works?filter=doi:10.1002%2Fempty"
            ),
        )
        # Responses stay buffered until flush().
        cap(resp_404)
        cap(resp_200)
        cap(resp_url_200)
        assert store.stats()["responses"] == 0
        assert cap.ids == []

        cap.flush()
        assert store.stats()["responses"] == 3
        id_404, id_200, id_url_200 = cap.ids

        # Body match wins for successful responses even when URL differs.
        pid_present = Pid(scheme="doi", value="10.1002/present")
        assert cap.response_for(pid_present) == id_200
        assert cap.response_ids_for(pid_present) == [id_200]

        # Non-2xx 404 matches percent-decoded request URL accurately.
        pid_missing = Pid(scheme="doi", value="10.1002/missing")
        assert cap.response_for(pid_missing) == id_404
        assert cap.response_ids_for(pid_missing) == [id_404]

        # Empty 200 matches URL when body lacks the pid.
        pid_empty = Pid(scheme="doi", value="10.1002/empty")
        assert cap.response_for(pid_empty) == id_url_200
        assert cap.response_ids_for(pid_empty) == [id_url_200]

        # Fallback to all ids only when neither body nor URL matches.
        pid_unknown = Pid(scheme="doi", value="10.9999/neither")
        assert cap.response_for(pid_unknown) is None
        assert cap.response_ids_for(pid_unknown) == [id_404, id_200, id_url_200]


async def test_concurrent_resolves_share_store_and_isolate_run_state(
    tmp_path: Path,
) -> None:
    path = tmp_path / "concurrent.sqlite"
    payload = _fixture("crossref/adma-funders-jats-abstract.json")

    def crossref_handler(request: httpx.Request) -> httpx.Response:
        if CROSSREF_DOI in unquote(str(request.url)):
            return httpx.Response(200, json=payload)
        return httpx.Response(404, text="not found")

    def openalex_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": []})

    def doi_handler(request: httpx.Request) -> httpx.Response:
        # Fail agency lookup for SECOND_DOI, succeed for CROSSREF_DOI.
        if SECOND_DOI in unquote(str(request.url)):
            return httpx.Response(500, json={})
        return httpx.Response(200, json=[{"DOI": CROSSREF_DOI, "RA": "Crossref"}])

    cr = _crossref_client(crossref_handler)
    oa = _openalex_client(openalex_handler)
    dc = _doi_client(doi_handler)
    try:
        with Store(path) as store:
            resolver = Resolver(
                EntityKind.WORK,
                sources=["crossref", "openalex"],
                store=store,
                rounds=1,
                clients={"crossref": cr, "openalex": oa, "doi.org": dc},
            )
            res_a, res_b = await asyncio.gather(
                resolver.resolve([Pid(scheme="doi", value=CROSSREF_DOI)]),
                resolver.resolve([Pid(scheme="doi", value=SECOND_DOI)]),
            )
            assert not hasattr(resolver, "_asks")
            assert not hasattr(resolver, "_routing")
            assert not hasattr(resolver, "_routing_error")

            assert res_a[0].routing == "agency"
            assert res_a[0].routing_error is None
            assert res_a[0].entity is not None
            assert res_b[0].routing == "all-sources"
            assert res_b[0].routing_error is not None
            assert res_b[0].entity is None

            ask_found = store.latest_ask("crossref", "doi", CROSSREF_DOI, entity="work")
            ask_missing = store.latest_ask("crossref", "doi", SECOND_DOI, entity="work")
            assert ask_found is not None and ask_found.outcome == "found"
            assert ask_missing is not None and ask_missing.outcome == "failed"
            assert len(ask_missing.response_ids) == 1
            assert store.response_meta(ask_missing.response_ids[0]).status == 404
            assert not store._db.in_transaction
    finally:
        await cr.aclose()
        await oa.aclose()
        await dc.aclose()


async def test_other_connection_writes_during_slow_round(tmp_path: Path) -> None:
    path = tmp_path / "wal.sqlite"
    entered = asyncio.Event()
    release = asyncio.Event()
    payload = _fixture("crossref/adma-funders-jats-abstract.json")

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        entered.set()
        await release.wait()
        return httpx.Response(200, json=payload)

    cr = _crossref_client(slow_handler)
    try:
        with Store(path) as store:
            resolver = Resolver(
                EntityKind.WORK,
                sources=["crossref"],
                store=store,
                rounds=1,
                route_by_agency=False,
                clients={"crossref": cr},
            )
            task = asyncio.create_task(
                resolver.resolve([Pid(scheme="doi", value=CROSSREF_DOI)])
            )
            await entered.wait()
            assert not store._db.in_transaction

            # A second SQLite connection writing during the in-flight round
            # must succeed immediately without "database is locked".
            other = sqlite3.connect(path, timeout=0.5)
            try:
                other.execute(
                    "INSERT INTO responses (source, method, url, status, content_type,"
                    " body, size, compressed, fetched_at)"
                    " VALUES ('other', 'GET', 'https://other', 200, NULL, ?, 2, 0, ?)",
                    (b"{}", datetime(2026, 1, 1, tzinfo=UTC).isoformat()),
                )
                other.commit()
            finally:
                other.close()

            release.set()
            [result] = await task
            assert result.entity is not None
            assert store.stats()["responses"] == 2
            assert not store._db.in_transaction
    finally:
        await cr.aclose()


async def test_enrich_persists_held_records_when_no_round_runs() -> None:
    held = SourceRecord(
        source="oai",
        record_id="oai:example:1",
        fetched_at=datetime(2026, 12, 19, tzinfo=UTC),
        facts=WorkFacts(title="Held work"),
        links=[Link(kind=LinkKind.SAME, pid=Pid(scheme="oai", value="oai:example:1"))],
    )
    with Store() as store:
        resolver = Resolver(EntityKind.WORK, sources=["crossref"], store=store)
        entities = await resolver.enrich([held])
        assert len(entities) == 1
        assert len(store.records(EntityKind.WORK)) == 1
        assert not store._db.in_transaction
