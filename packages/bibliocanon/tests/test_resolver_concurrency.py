"""Tests for Stream 2A store/resolver changes: BC-44, BC-10, BC-9, BC-37, BC-40."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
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

        # Legacy flush() memoizes lookups so response_ids_for does not rescan.
        cap.bodies.clear()
        cap.urls.clear()
        assert cap.response_for(pid_present) == id_200
        assert cap.response_ids_for(pid_present) == [id_200]
        assert cap.response_for(pid_missing) == id_404
        assert cap.response_for(pid_unknown) is None
        assert cap.response_ids_for(pid_unknown) == [id_404, id_200, id_url_200]


def test_capture_stream_flush_precedence_and_no_body_retention() -> None:
    with Store() as store:
        cap = _Capture("crossref", store)
        # Response 1 mentions pid_both only in its URL, and is a 404 whose body
        # mentions pid_404_body (non-2xx bodies must not count as body matches).
        resp_url_first = httpx.Response(
            404,
            text="10.1002/ignored-404-body",
            request=httpx.Request(
                "GET", "https://api.crossref.org/works/10.1002%2Fboth"
            ),
        )
        # Response 2 mentions pid_both in its 200 body; body must win over the
        # earlier URL match on response 1.
        resp_body_second = httpx.Response(
            200,
            json={"message": {"DOI": "10.1002/BOTH"}},
            request=httpx.Request("GET", "https://api.crossref.org/works/batch"),
        )
        resp_url_only = httpx.Response(
            200,
            json={"results": []},
            request=httpx.Request(
                "GET", "https://api.openalex.org/works?filter=doi:10.1002%2Fempty"
            ),
        )
        cap(resp_url_first)
        cap(resp_body_second)
        cap(resp_url_only)

        pid_both = Pid(scheme="doi", value="10.1002/both")
        pid_empty = Pid(scheme="doi", value="10.1002/empty")
        pid_404_body = Pid(scheme="doi", value="10.1002/ignored-404-body")
        pid_unknown = Pid(scheme="doi", value="10.9999/neither")
        pid_blank = Pid(scheme="doi", value="")

        cap.flush([pid_both, pid_empty, pid_404_body, pid_unknown, pid_blank])

        assert store.stats()["responses"] == 3
        assert cap.responses == []
        assert cap.bodies == []
        assert cap.urls == []
        id_url_first, id_body_second, id_url_only = cap.ids

        assert cap.response_for(pid_both) == id_body_second
        assert cap.response_ids_for(pid_both) == [id_body_second]
        assert cap.response_for(pid_empty) == id_url_only
        assert cap.response_ids_for(pid_empty) == [id_url_only]
        assert cap.response_for(pid_404_body) is None
        assert cap.response_ids_for(pid_404_body) == cap.ids
        assert cap.response_for(pid_unknown) is None
        assert cap.response_ids_for(pid_unknown) == cap.ids
        assert cap.response_for(pid_blank) is None
        assert cap.response_ids_for(pid_blank) == cap.ids


def test_capture_stream_flush_empty_pids_retains_no_bodies() -> None:
    with Store() as store:
        cap = _Capture("crossref", store)
        cap(
            httpx.Response(
                200,
                json={"message": {"DOI": "10.1002/present"}},
                request=httpx.Request("GET", "https://api.crossref.org/works/a"),
            )
        )
        cap.flush([])
        assert store.stats()["responses"] == 1
        assert len(cap.ids) == 1
        assert cap.bodies == []
        assert cap.urls == []
        assert cap.response_for(Pid(scheme="doi", value="10.1002/present")) is None


def test_capture_stream_flush_overlapping_needles_and_regex_metachars() -> None:
    with Store() as store:
        cap = _Capture("crossref", store)
        resp_1 = httpx.Response(
            200,
            text="payload 10.1000/12 and abcd and 10.1000/a+b(c)[d]?$",
            request=httpx.Request("GET", "https://api.example.org/batch/1"),
        )
        resp_2 = httpx.Response(
            200,
            text="payload 10.1000/1 only",
            request=httpx.Request("GET", "https://api.example.org/batch/2"),
        )
        cap(resp_1)
        cap(resp_2)

        pids = [
            Pid(scheme="doi", value="10.1000/1"),
            Pid(scheme="doi", value="10.1000/12"),
            Pid(scheme="doi", value="1000/12"),
            Pid(scheme="custom", value="abc"),
            Pid(scheme="custom", value="bcd"),
            Pid(scheme="custom", value="10.1000/a+b(c)[d]?$"),
        ]
        cap.flush(pids)
        id_1, _id_2 = cap.ids

        # Every needle is a substring of resp_1's body, so all must match id_1.
        for pid in pids:
            assert cap.response_for(pid) == id_1
            assert cap.response_ids_for(pid) == [id_1]
        assert cap.bodies == []
        assert cap.urls == []


def test_capture_stream_flush_suppresses_response_not_read() -> None:
    with Store() as store:
        cap = _Capture("crossref", store)
        unread = httpx.Response(
            200,
            stream=httpx.ByteStream(b'{"DOI": "10.1002/only-in-unread-body"}'),
            request=httpx.Request(
                "GET", "https://api.crossref.org/works/10.1002%2Funread-url"
            ),
        )
        cap(unread)

        pid_url = Pid(scheme="doi", value="10.1002/unread-url")
        pid_body = Pid(scheme="doi", value="10.1002/only-in-unread-body")
        cap.flush([pid_url, pid_body])

        assert store.stats()["responses"] == 1
        [rid] = cap.ids
        assert cap.response_for(pid_url) == rid
        assert cap.response_ids_for(pid_url) == [rid]
        assert cap.response_for(pid_body) is None
        assert cap.response_ids_for(pid_body) == [rid]
        assert cap.bodies == []
        assert cap.urls == []


def test_capture_stream_flush_scales_linearly() -> None:
    def run_workload(count: int) -> float:
        pad = "x" * 2800
        pids = [
            Pid(scheme="doi", value=f"10.1002/adma.{202000000 + i}")
            for i in range(count)
        ]
        missing = [
            Pid(scheme="doi", value=f"10.9999/missing.{i}") for i in range(count // 5)
        ]
        all_pids = pids + missing
        with Store() as store:
            cap = _Capture("crossref", store)
            for pid in pids:
                body = json.dumps({"message": {"DOI": pid.value, "pad": pad}})
                cap(
                    httpx.Response(
                        200,
                        text=body,
                        request=httpx.Request(
                            "GET", f"https://api.crossref.org/works/{pid.value}"
                        ),
                    )
                )
            start = time.perf_counter()
            with store.transaction():
                cap.flush(all_pids)
            for expected_id, pid in zip(cap.ids, pids, strict=True):
                assert cap.response_for(pid) == expected_id
                assert cap.response_ids_for(pid) == [expected_id]
            for pid in missing:
                assert cap.response_for(pid) is None
                assert len(cap.response_ids_for(pid)) == count
            elapsed = time.perf_counter() - start
            assert cap.bodies == []
            assert cap.urls == []
            return elapsed

    small = run_workload(150)
    large = run_workload(750)
    # 5x larger batch: quadratic growth would be ~25x; linear growth stays ~5x.
    assert large / max(small, 1e-6) < 15.0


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
