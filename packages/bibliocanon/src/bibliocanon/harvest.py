"""OAI-PMH harvests: a repository's works and one venue record as a list."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
from pydantic_settings import SettingsConfigDict

from bibliofabric import BaseApiClient, BaseApiSettings, OaiPmhResource
from bibliofabric.oai import OaiRecord

from .adapters.venue.oai import oai_venue
from .adapters.work.oai import SOURCE, oai_work
from .record import SourceRecord
from .store import Store

logger = logging.getLogger(__name__)

REQUESTS_PER_SECOND = 1.0
"""OAI-PMH politeness pace; repositories ask harvesters to stay at one request a second."""


class OaiSettings(BaseApiSettings):
    """Settings of the OAI harvest client, read from ``OAI_`` variables."""

    model_config = SettingsConfigDict(
        env_prefix="OAI_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


class _StoreCapture:
    """Stores every harvest response and matches records to the response that carried them."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.bodies: list[tuple[int, str]] = []

    def __call__(self, response: httpx.Response) -> None:
        response_id = self.store.add_response(SOURCE, response)
        if response.is_success:
            self.bodies.append((response_id, response.text.lower()))

    def response_for(self, record_id: str) -> int | None:
        """The id of the first successful response whose body has ``record_id``."""
        needle = record_id.lower()
        return next((rid for rid, body in self.bodies if needle in body), None)


def _client(endpoint: str) -> BaseApiClient:
    """The HTTP client for one endpoint; redirects are followed because
    repositories move hosts (arXiv's OAI 301s to ``oaipmh.arxiv.org``)."""
    return BaseApiClient(
        base_url=endpoint,
        settings=OaiSettings(
            follow_redirects=True, max_requests_per_second=REQUESTS_PER_SECOND
        ),
    )


def _work_record(
    record: OaiRecord, fetched_at: datetime, repository: str | None
) -> SourceRecord | None:
    """The record as a work; deleted records and adapter failures are skipped."""
    header = record.header
    if header is None or header.deleted:
        return None
    try:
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
) -> list[SourceRecord]:
    """Harvest one OAI-PMH repository into source records.

    The list starts with exactly one venue record from ``Identify``, whose
    repository name also stands in as the venue of works without a journal
    in dc:source. Deleted records are skipped, and a record whose adapter
    raises is logged and skipped rather than ending the walk. ``limit``
    caps the number of work records in the result; the venue record does
    not count. With a ``store``, every HTTP response goes in and each
    record keeps the id of the response that carried it.
    """
    capture = _StoreCapture(store) if store is not None else None

    def finish(built: list[SourceRecord]) -> list[SourceRecord]:
        if capture is None:
            return built
        for record in built:
            record.response_id = capture.response_for(record.record_id)
        return built

    records: list[SourceRecord] = []
    async with _client(endpoint) as client:
        if capture is not None:
            client.add_response_listener(capture)
        resource = OaiPmhResource(client, endpoint=endpoint)
        fetched_at = datetime.now(UTC)
        identify = await resource.identify()
        records.append(oai_venue(identify, endpoint=endpoint, fetched_at=fetched_at))
        repository = (
            identify.identify.repository_name if identify.identify is not None else None
        )
        taken = 0
        async for page in resource.iterate_pages(
            "ListRecords",
            metadata_prefix=metadata_prefix,
            from_=from_date,
            until=until,
            oai_set=set_spec,
            limit=limit,
        ):
            for item in page.records:
                if limit is not None and taken >= limit:
                    return finish(records)
                work = _work_record(item, fetched_at, repository)
                if work is not None:
                    records.append(work)
                    taken += 1
    return finish(records)


async def get_records(endpoint: str, identifiers: list[str]) -> list[SourceRecord]:
    """Fetch the named records via ``GetRecord``.

    Unknown identifiers, deleted records, and records whose adapter raises
    are logged and skipped, so the result can be shorter than
    ``identifiers``.
    """
    records: list[SourceRecord] = []
    async with _client(endpoint) as client:
        resource = OaiPmhResource(client, endpoint=endpoint)
        fetched_at = datetime.now(UTC)
        for identifier in identifiers:
            try:
                answer = await resource.get_record(identifier, "oai_dc")
            except Exception as error:  # noqa: BLE001 - same policy as harvest
                logger.warning("Skipping OAI GetRecord %s: %s", identifier, error)
                continue
            if answer.record is None:
                logger.warning("Skipping OAI GetRecord %s: no record", identifier)
                continue
            record = _work_record(answer.record, fetched_at, None)
            if record is not None:
                records.append(record)
    return records


__all__ = ["REQUESTS_PER_SECOND", "get_records", "harvest"]
