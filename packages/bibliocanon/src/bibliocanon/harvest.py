"""OAI-PMH harvests: a repository's works and one venue record as a list."""

from __future__ import annotations

import asyncio
import logging
from contextlib import AsyncExitStack
from datetime import UTC, datetime

import httpx
from bibliofabric import BaseApiClient, BaseApiSettings, OaiPmhResource
from bibliofabric.oai import OaiRecord
from pydantic_settings import SettingsConfigDict

from .adapters.venue.oai import oai_venue
from .adapters.work.oai import SOURCE, oai_work
from .adapters.work.oai_cerif import oai_cerif_record
from .record import SourceRecord
from .resolver import ClientLike
from .store import Store, prepare_response

logger = logging.getLogger(__name__)

REQUESTS_PER_SECOND = 1.0
"""OAI-PMH politeness pace; repositories ask harvesters to stay at one request a second."""


class OaiSettings(BaseApiSettings):
    """Settings of the OAI harvest client, read from ``OAI_`` variables."""

    model_config = SettingsConfigDict(
        env_prefix="OAI_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


class _StoreCapture:
    """Buffers harvest responses until flushed to the store."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.responses: list[httpx.Response] = []
        self.ids: list[int] = []

    def __call__(self, response: httpx.Response) -> None:
        self.responses.append(response)

    def flush(self) -> None:
        """Persist buffered responses to the store."""
        if not self.responses:
            return
        pending = list(self.responses)
        self.responses.clear()
        prepared = [prepare_response(SOURCE, response) for response in pending]
        self.ids.extend(self.store.add_prepared_responses(prepared))

    def latest(self) -> int | None:
        """The id of the response that produced the answer being walked."""
        return self.ids[-1] if self.ids else None


async def _open_client(
    stack: AsyncExitStack,
    endpoint: str,
    client: ClientLike | None,
    capture: _StoreCapture | None,
) -> BaseApiClient:
    if client is None:
        http = await stack.enter_async_context(_client(endpoint))
    elif isinstance(client, BaseApiClient):
        http = client  # the caller owns it and closes it
    else:
        http = await stack.enter_async_context(client())
    if capture is not None:
        http.add_response_listener(capture)
        # A reused client must not keep this harvest's listener (BC-1).
        stack.callback(http.remove_response_listener, capture)
    return http


def _client(endpoint: str) -> BaseApiClient:
    """The HTTP client for one endpoint; redirects are followed because
    repositories move hosts (arXiv's OAI 301s to ``oaipmh.arxiv.org``)."""
    return BaseApiClient(
        base_url=endpoint,
        settings=OaiSettings(
            follow_redirects=True, max_requests_per_second=REQUESTS_PER_SECOND
        ),
    )


def _source_record(
    record: OaiRecord, fetched_at: datetime, repository: str | None
) -> SourceRecord | None:
    """The record as a source record of its entity kind.

    Deleted records and adapter failures are skipped. Under ``oai_dc``
    the adapter maps works; under ``oai_cerif_openaire`` the CERIF
    adapter maps publications and products to works, persons and
    organisation units to their own kinds, and projects to project
    records.
    """
    header = record.header
    if header is None or header.deleted:
        return None
    try:
        if record.cerif is not None:
            return oai_cerif_record(
                record, fetched_at=fetched_at, repository=repository
            )
        return oai_work(record, fetched_at=fetched_at, repository=repository)
    except Exception as error:  # noqa: BLE001 - one bad record must not kill a harvest
        logger.warning("Skipping OAI record %s: %s", header.identifier, error)
        return None


async def harvest(
    endpoint: str,
    *,
    metadata_prefix: str = "oai_dc",
    set_spec: str | None = None,
    from_date: str | None = None,
    until: str | None = None,
    limit: int | None = None,
    store: Store | None = None,
    client: ClientLike | None = None,
) -> list[SourceRecord]:
    """Harvest one OAI-PMH repository into source records.

    The list starts with exactly one venue record from ``Identify``, whose
    repository name also stands in as the venue of works without a journal
    in dc:source. ``metadata_prefix`` is ``oai_dc`` by default; use
    ``oai_cerif_openaire`` for repositories that speak the OpenAIRE CERIF
    profile (Dutch CRIS systems such as Pure), which carries structured
    authors, affiliations, funding, and identifiers that Dublin Core
    cannot. Deleted records are skipped, and a record whose adapter
    raises is logged and skipped rather than ending the walk. ``limit``
    caps the number of records in the result; the venue record does
    not count. With a ``store``, every HTTP response goes in and each
    record keeps the id of the response that carried it. ``client``
    swaps the harvest client (a ready client the caller closes, or a
    zero-arg factory built per call); without it the client comes from
    the ``OAI_`` settings.
    """
    capture = _StoreCapture(store) if store is not None else None

    records: list[SourceRecord] = []
    async with AsyncExitStack() as stack:
        http = await _open_client(stack, endpoint, client, capture)
        resource = OaiPmhResource(http, endpoint=endpoint)
        fetched_at = datetime.now(UTC)
        identify = await resource.identify()
        if capture is not None:
            await asyncio.to_thread(capture.flush)
        identify_id = capture.latest() if capture is not None else None
        venue = oai_venue(identify, endpoint=endpoint, fetched_at=fetched_at)
        venue.response_id = identify_id
        records.append(venue)
        repository = (
            identify.identify.repository_name if identify.identify is not None else None
        )
        taken = 0
        # ``limit`` is enforced here, not in the walker: deleted records cost
        # a page upstream but must not count toward the live-record limit.
        async for page in resource.iterate_pages(
            "ListRecords",
            metadata_prefix=metadata_prefix,
            from_=from_date,
            until=until,
            oai_set=set_spec,
        ):
            if capture is not None:
                await asyncio.to_thread(capture.flush)
            response_id = capture.latest() if capture is not None else None
            for item in page.records:
                item_record = _source_record(item, fetched_at, repository)
                if item_record is not None:
                    item_record.response_id = response_id
                    records.append(item_record)
                    taken += 1
                if limit is not None and taken >= limit:
                    return records
    return records


async def get_records(
    endpoint: str,
    identifiers: list[str],
    *,
    metadata_prefix: str = "oai_dc",
    store: Store | None = None,
    client: ClientLike | None = None,
) -> list[SourceRecord]:
    """Fetch the named records via ``GetRecord``.

    ``metadata_prefix`` works as in :func:`harvest`. Unknown identifiers,
    deleted records, and records whose adapter raises are logged and
    skipped, so the result can be shorter than ``identifiers``. With a
    ``store``, every HTTP response goes in and each record keeps the id of
    the response that carried it. ``client`` swaps the harvest client (a
    ready client the caller closes, or a zero-arg factory built per call);
    without it the client comes from the ``OAI_`` settings.
    """
    capture = _StoreCapture(store) if store is not None else None
    records: list[SourceRecord] = []
    async with AsyncExitStack() as stack:
        http = await _open_client(stack, endpoint, client, capture)
        resource = OaiPmhResource(http, endpoint=endpoint)
        fetched_at = datetime.now(UTC)
        for identifier in identifiers:
            try:
                answer = await resource.get_record(identifier, metadata_prefix)
            except Exception as error:  # noqa: BLE001 - same policy as harvest
                if capture is not None:
                    await asyncio.to_thread(capture.flush)
                logger.warning("Skipping OAI GetRecord %s: %s", identifier, error)
                continue
            if capture is not None:
                await asyncio.to_thread(capture.flush)
            if answer.record is None:
                logger.warning("Skipping OAI GetRecord %s: no record", identifier)
                continue
            record = _source_record(answer.record, fetched_at, None)
            if record is not None:
                record.response_id = capture.latest() if capture is not None else None
                records.append(record)
    return records


__all__ = ["REQUESTS_PER_SECOND", "get_records", "harvest"]
