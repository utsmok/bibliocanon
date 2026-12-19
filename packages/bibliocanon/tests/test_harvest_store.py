"""Tests for harvest/get_records store capture and commit behavior (BC-39, BC-44)."""

from __future__ import annotations

from pathlib import Path

import httpx
from bibliofabric import BaseApiClient

from bibliocanon import EntityKind, Store
from bibliocanon.harvest import OaiSettings, get_records, harvest

OAI_FIXTURES = Path(__file__).parent / "fixtures" / "work" / "oai"
ENDPOINT = "https://example.org/oai"
REDIRECTED_ENDPOINT = "https://moved.example.org/oai"


def _client(handler) -> BaseApiClient:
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


async def test_harvest_venue_tracks_identify_response_after_redirect(
    tmp_path: Path,
) -> None:
    identify = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page = (OAI_FIXTURES / "hal-record.xml").read_text()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "example.org" and "Identify" in str(request.url):
            return httpx.Response(
                301,
                headers={"location": f"{REDIRECTED_ENDPOINT}?verb=Identify"},
            )
        if "Identify" in str(request.url):
            return httpx.Response(200, text=identify)
        return httpx.Response(200, text=page)

    client = _client(handler)
    path = tmp_path / "harvest.sqlite"
    try:
        with Store(path) as store:
            records = await harvest(ENDPOINT, store=store, client=client)
            assert not store._db.in_transaction
            venue = next(r for r in records if r.kind is EntityKind.VENUE)
            assert venue.response_id is not None
            meta = store.response_meta(venue.response_id)
            assert meta.status == 200
            assert store.response_body(venue.response_id) == identify.encode()
            assert store.stats()["responses"] == 2
            assert client._response_listeners == []
    finally:
        await client.aclose()


async def test_harvest_venue_uses_latest_identify_response_not_first(
    tmp_path: Path, monkeypatch
) -> None:
    identify = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page = (OAI_FIXTURES / "hal-record.xml").read_text()
    sent_extra = False

    def handler(request: httpx.Request) -> httpx.Response:
        if "Identify" in str(request.url):
            return httpx.Response(200, text=identify)
        return httpx.Response(200, text=page)

    client = _client(handler)
    orig_add = client.add_response_listener

    def add_with_prior(listener) -> None:
        nonlocal sent_extra
        orig_add(listener)
        if not sent_extra:
            sent_extra = True
            # Simulate an earlier redirect response captured before Identify 200.
            listener(
                httpx.Response(
                    301,
                    request=httpx.Request("GET", f"{ENDPOINT}?verb=Identify"),
                    headers={"location": REDIRECTED_ENDPOINT},
                )
            )

    monkeypatch.setattr(client, "add_response_listener", add_with_prior)
    path = tmp_path / "harvest_latest.sqlite"
    try:
        with Store(path) as store:
            records = await harvest(ENDPOINT, store=store, client=client)
            venue = next(r for r in records if r.kind is EntityKind.VENUE)
            assert venue.response_id is not None
            meta = store.response_meta(venue.response_id)
            assert meta.status == 200
            assert store.response_body(venue.response_id) == identify.encode()
            assert store.stats()["responses"] == 3
    finally:
        await client.aclose()


async def test_get_records_stores_responses_and_removes_listener(
    tmp_path: Path,
) -> None:
    page = (OAI_FIXTURES / "hal-record.xml").read_text()
    get_record_xml = page.replace("ListRecords", "GetRecord").replace(
        "<resumptionToken/>", ""
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert "GetRecord" in str(request.url)
        return httpx.Response(200, text=get_record_xml)

    client = _client(handler)
    path = tmp_path / "get_records.sqlite"
    try:
        with Store(path) as store:
            records = await get_records(
                ENDPOINT,
                ["oai:hal:1"],
                store=store,
                client=client,
            )
            assert len(records) == 1
            assert records[0].response_id is not None
            assert (
                store.response_body(records[0].response_id) == get_record_xml.encode()
            )
            assert not store._db.in_transaction
            assert client._response_listeners == []
    finally:
        await client.aclose()
