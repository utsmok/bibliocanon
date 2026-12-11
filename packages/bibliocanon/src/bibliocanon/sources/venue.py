"""Venue sources: each looks venues up by ISSN."""

from __future__ import annotations

from typing import Any

from bibliofabric.crossref import CrossrefClient
from bibliofabric.doaj import DoajClient
from bibliofabric.issn import IssnClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.openalex.models import Institution, Publisher, Source
from bibliofabric.wikidata import WikidataClient

from ..adapters import venue as adapters
from ..adapters.venue import HostOrg, OpenAlexSource, PortalRecord
from ..model import EntityKind, Pid
from .base import Fetched, SourceSpec, batch, per_pid

KIND = EntityKind.VENUE
_ISSN = frozenset({"issn"})


def _issn(raw: str) -> Pid | None:
    return Pid.of("issn", raw)


def _openalex_id(url: str) -> str:
    """``https://openalex.org/P4310319908`` -> ``P4310319908``."""
    return url.strip().rsplit("/", 1)[-1].upper()


async def _fetch_issn(client: IssnClient, pids: list[Pid]) -> Fetched:
    """Fetch the record node and the ISSN-L node of every ISSN (2-3 requests each).

    The record route often hides the ISSN-L node (V2), so the cluster comes
    from the ISSN-L route; the client resolves a member ISSN through the
    record route when the Portal serves it only under the ISSN-L value.
    """

    async def one(pid: Pid) -> list[Any]:
        record = await client.records.get(pid.value)
        try:
            cluster = await client.issn_l.get(record.issn_l or pid.value)
        except Exception:  # noqa: BLE001 - the Portal has no ISSN-L for it
            cluster = None
        return [PortalRecord(record=record, cluster=cluster)]

    return await per_pid(one, pids)


async def _fetch_doaj(client: DoajClient, pids: list[Pid]) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.journals.get(pid.value)]

    return await per_pid(one, pids)


async def _fetch_crossref(client: CrossrefClient, pids: list[Pid]) -> Fetched:
    """Fetch one journal per ISSN; 404 for e-ISSN-only journals is no answer."""

    async def one(pid: Pid) -> list[Any]:
        return [await client.journals.get(pid.value)]

    return await per_pid(one, pids)


async def _fetch_openalex(client: OpenAlexClient, pids: list[Pid]) -> Fetched:
    """Fetch sources by ISSN in batches, plus one batch for the host orgs."""

    async def call(values: list[str]) -> dict[str, Any]:
        sources: dict[str, Source] = await client.sources.batch_get(
            values, field="issn"
        )
        hosts = await _host_orgs(client, list(sources.values()))
        return {
            key: OpenAlexSource(
                source=source,
                host=hosts.get(
                    _openalex_id(source.host_organization)
                    if source.host_organization
                    else ""
                ),
            )
            for key, source in sources.items()
        }

    return await batch(call, pids, _issn)


async def _host_orgs(
    client: OpenAlexClient, sources: list[Source]
) -> dict[str, HostOrg]:
    """Resolve the host organizations to names and ROR ids in two batched calls."""
    urls = {source.host_organization for source in sources if source.host_organization}
    by_kind: dict[str, dict[str, str]] = {"publishers": {}, "institutions": {}}
    for url in urls:
        key = _openalex_id(url)
        kind = "publishers" if key.startswith("P") else "institutions"
        by_kind[kind][key] = url
    hosts: dict[str, HostOrg] = {}
    for kind, keys in by_kind.items():
        if not keys:
            continue
        resource: Any = (
            client.publishers if kind == "publishers" else client.institutions
        )
        found: dict[str, Publisher | Institution] = await resource.batch_get(
            list(keys), field="id"
        )
        for key in keys:
            if model := found.get(key):
                ror_pid = (
                    Pid.of("ror", model.ids.ror) if model.ids is not None else None
                )
                hosts[key] = HostOrg(
                    name=model.display_name, ror=ror_pid.value if ror_pid else None
                )
    return hosts


async def _fetch_wikidata(client: WikidataClient, pids: list[Pid]) -> Fetched:
    """Answer every ISSN with one SPARQL query over a ``VALUES`` clause."""
    query = """SELECT ?issn ?item ?itemLabel ?issnl ?publisherLabel ?cc WHERE {
  VALUES ?issn { %(values)s }
  ?item wdt:P236 ?issn .
  OPTIONAL { ?item wdt:P7363 ?issnl }
  OPTIONAL { ?item wdt:P123 ?publisher }
  OPTIONAL { ?item wdt:P495 ?country . ?country wdt:P297 ?cc }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} LIMIT 1000"""

    async def call(values: list[str]) -> dict[str, Any]:
        result = await client.sparql.query(
            query % {"values": " ".join(f'"{v}"' for v in values)}
        )
        rows: dict[str, Any] = {}
        for row in result.results.bindings if result.results else []:
            issn, item = row.get("issn"), row.get("item")
            if issn is None or item is None:
                continue
            qid = item.value.rsplit("/", 1)[-1]
            rows[f"{issn.value}:{qid}"] = row
        return rows

    def key(raw: str) -> Pid | None:
        return Pid.of("issn", raw.rsplit(":", 1)[0])

    return await batch(call, pids, key)


SPECS: tuple[SourceSpec, ...] = (
    SourceSpec("issn", KIND, _ISSN, IssnClient, _fetch_issn, adapters.issn_venue),
    SourceSpec("doaj", KIND, _ISSN, DoajClient, _fetch_doaj, adapters.doaj_venue),
    SourceSpec(
        "crossref",
        KIND,
        _ISSN,
        CrossrefClient,
        _fetch_crossref,
        adapters.crossref_venue,
    ),
    SourceSpec(
        "openalex",
        KIND,
        _ISSN,
        OpenAlexClient,
        _fetch_openalex,
        adapters.openalex_venue,
    ),
    SourceSpec(
        "wikidata",
        KIND,
        _ISSN,
        WikidataClient,
        _fetch_wikidata,
        adapters.wikidata_venue,
    ),
)

__all__ = ["KIND", "SPECS"]
