"""Venue sources: each looks venues up by ISSN, ISSN-L, an OpenAlex source id, or a Wikidata QID."""

from __future__ import annotations

from typing import Any

from bibliofabric import NotFoundError, WithheldError
from bibliofabric.crossref import CrossrefClient
from bibliofabric.doaj import DoajClient
from bibliofabric.issn import IssnClient
from bibliofabric.jct import JctClient
from bibliofabric.jufo import JufoClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.openalex.models import Institution, Publisher, Source
from bibliofabric.re3data import Re3dataClient
from bibliofabric.wikidata import WikidataClient
from bibliofabric.zenodo import ZenodoClient

from ..adapters import venue as adapters
from ..adapters.venue import HostOrg, OpenAlexSource, PortalRecord
from ..adapters.venue.opt_in import jct_venue, jufo_venue, openapc_venue, re3data_venue
from ..model import EntityKind, Pid
from .base import Fetched, SourceSpec, batch, per_pid, scheme_of

KIND = EntityKind.VENUE
_ISSN = frozenset({"issn", "issnl"})
_OPENALEX_ID = frozenset({"openalex"})
_QID = frozenset({"wikidata"})


def _issn(raw: str) -> Pid | None:
    return Pid.of("issn", raw)


def _openalex_id(url: str) -> str:
    """``https://openalex.org/P4310319908`` -> ``P4310319908``."""
    return url.strip().rsplit("/", 1)[-1].upper()


async def _fetch_issn(client: IssnClient, pids: list[Pid], timeout: float) -> Fetched:
    """Fetch the record node and the ISSN-L node of every ISSN (2-3 requests each).

    The record route often hides the ISSN-L node (V2), so the cluster comes
    from the ISSN-L route; the client resolves a member ISSN through the
    record route when the Portal serves it only under the ISSN-L value.
    An ISSN-L pid resolves through the ISSN-L route first, then the record
    route for the cluster's first member.
    """

    async def one(pid: Pid) -> list[Any]:
        if scheme_of(pid) == "issnl":
            cluster = await client.issn_l.get(pid.value)
            parts = cluster.has_part or []
            member = next(
                (
                    part.identifier or (part.id or "").rsplit("/", 1)[-1]
                    for part in parts
                ),
                None,
            )
            try:
                record = await client.records.get(member or pid.value)
            except WithheldError:
                raise  # the record exists; per_pid reports it as a failure
            except NotFoundError:  # the Portal has no record node for it
                return []
            return [PortalRecord(record=record, cluster=cluster)]
        record = await client.records.get(pid.value)
        try:
            cluster = await client.issn_l.get(record.issn_l or pid.value)
        except WithheldError:
            raise
        except NotFoundError:  # the Portal has no ISSN-L for it
            cluster = None
        return [PortalRecord(record=record, cluster=cluster)]

    return await per_pid(one, pids, timeout)


async def _fetch_doaj(client: DoajClient, pids: list[Pid], timeout: float) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.journals.get(pid.value)]

    return await per_pid(one, pids, timeout)


async def _fetch_crossref(
    client: CrossrefClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Fetch one journal per ISSN; 404 for e-ISSN-only journals is no answer."""

    async def one(pid: Pid) -> list[Any]:
        return [await client.journals.get(pid.value)]

    return await per_pid(one, pids, timeout)


async def _fetch_openalex(
    client: OpenAlexClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Fetch sources by ISSN and ISSN-L in batches, by source id, plus host
    org batches.

    The ISSN and ISSN-L filters key answers back through different fields
    of the source, so the two schemes batch separately; an OpenAlex id
    filters through the ``openalex`` filter and keys back through the
    source's own id.
    """
    result = Fetched()
    for scheme, field in (("issn", "issn"), ("issnl", "issn_l"), ("openalex", "id")):
        group = [pid for pid in pids if scheme_of(pid) == scheme]
        if not group:
            continue

        async def call(values: list[str], field: str = field) -> dict[str, Any]:
            sources: dict[str, Source] = await client.sources.batch_get(
                values, field=field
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

        fetched = await batch(
            call, group, lambda raw, scheme=scheme: Pid.of(scheme, raw), timeout
        )
        result.found.update(fetched.found)
        result.errors.update(fetched.errors)
    return result


async def _host_orgs(
    client: OpenAlexClient, sources: list[Source]
) -> dict[str, HostOrg]:
    """Resolve the host organizations to names and ROR ids in batched calls.

    The publisher of a journal is the root of the host organization's
    lineage (an imprint's parent chain), so every publisher host adds one
    batched call for its lineage root; a root that fails to resolve keeps
    the host entity itself. A publisher without a ROR id gets one through
    ROR's external-id lookup, from its Wikidata id, then its GRID id, when
    exactly one ROR record matches.
    """
    urls = {source.host_organization for source in sources if source.host_organization}
    by_kind: dict[str, dict[str, str]] = {"publishers": {}, "institutions": {}}
    for url in urls:
        key = _openalex_id(url)
        kind = "publishers" if key.startswith("P") else "institutions"
        by_kind[kind][key] = url
    hosts: dict[str, HostOrg] = {}
    roots: dict[str, str] = {}
    entities: dict[str, Publisher | Institution] = {}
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
            if (model := found.get(key)) is None:
                continue
            hosts[key] = _host_org(model)
            entities[key] = model
            if isinstance(model, Publisher) and model.lineage:
                roots[key] = _openalex_id(model.lineage[-1])
    pending = sorted({key for key in roots.values() if key not in hosts})
    if pending:
        for key, model in (
            await client.publishers.batch_get(pending, field="id")
        ).items():
            hosts[key] = _host_org(model)
            entities[key] = model
    resolved = dict(hosts)
    for key, root in roots.items():
        if root in hosts:
            resolved[key] = hosts[root]
    return resolved


def _host_org(model: Publisher | Institution) -> HostOrg:
    """The name and ROR id of an OpenAlex publisher or institution."""
    ror_pid = Pid.of("ror", model.ids.ror) if model.ids is not None else None
    return HostOrg(name=model.display_name, ror=ror_pid.value if ror_pid else None)


_WIKIDATA_QUERY = """SELECT ?issn ?item ?itemLabel ?issnl ?publisherLabel ?cc ?homepage (GROUP_CONCAT(DISTINCT ?langCode; separator=" ") AS ?langCodes) WHERE {
  VALUES ?id { %(values)s }
  { ?item wdt:P236 ?id . BIND(?id AS ?issn) }
  UNION
  { ?item wdt:P7363 ?id . OPTIONAL { ?item wdt:P236 ?issn } }
  OPTIONAL { ?item wdt:P7363 ?issnl }
  OPTIONAL { ?item wdt:P123 ?publisher }
  OPTIONAL { ?item wdt:P495 ?country . ?country wdt:P297 ?cc }
  OPTIONAL { ?item wdt:P856 ?homepage }
  OPTIONAL { ?item wdt:P407 ?language . ?language wdt:P424 ?langCode }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} GROUP BY ?issn ?item ?itemLabel ?issnl ?publisherLabel ?cc ?homepage LIMIT 1000"""

_WIKIDATA_QID_QUERY = """SELECT ?item ?itemLabel (GROUP_CONCAT(DISTINCT ?issnValue; separator=" ") AS ?issns) ?issnl ?publisherLabel ?cc ?homepage (SAMPLE(?openalex) AS ?openalexId) (GROUP_CONCAT(DISTINCT ?langCode; separator=" ") AS ?langCodes) WHERE {
  VALUES ?item { %(values)s }
  OPTIONAL { ?item wdt:P236 ?issnValue }
  OPTIONAL { ?item wdt:P7363 ?issnl }
  OPTIONAL { ?item wdt:P123 ?publisher }
  OPTIONAL { ?item wdt:P495 ?country . ?country wdt:P297 ?cc }
  OPTIONAL { ?item wdt:P856 ?homepage }
  OPTIONAL { ?item wdt:P407 ?language . ?language wdt:P424 ?langCode }
  OPTIONAL { ?item wdt:P10283 ?openalex }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} GROUP BY ?item ?itemLabel ?issnl ?publisherLabel ?cc ?homepage LIMIT 1000"""


async def _fetch_wikidata(
    client: WikidataClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Answer every ISSN and ISSN-L with one SPARQL query over a ``VALUES``
    clause, and every QID with one query per batch of items.

    The union matches items by ISSN (P236) and by ISSN-L (P7363); a row
    that matched through its ISSN-L keeps the queried value in ``?issnl``,
    so the answer keys back to the ``issnl`` pid, and carries the item's
    member ISSNs through the optional ``?issn`` binding. A QID lookup
    answers one row per item, carrying every P236, the ISSN-L, and the
    item's OpenAlex id (P10283), so the resolver expands through the other
    venue sources in the next round.
    """
    result = Fetched()
    groups = (("issn", "issn"), ("issnl", "issnl"))
    for scheme, binding in groups:
        group = [pid for pid in pids if scheme_of(pid) == scheme]
        if not group:
            continue

        async def call(values: list[str], binding: str = binding) -> dict[str, Any]:
            sparql = await client.sparql.query(
                _WIKIDATA_QUERY % {"values": " ".join(f'"{v}"' for v in values)}
            )
            rows: dict[str, Any] = {}
            for row in sparql.results.bindings if sparql.results else []:
                matched, item = row.get(binding), row.get("item")
                if matched is None or item is None:
                    continue
                qid = item.value.rsplit("/", 1)[-1]
                rows[f"{matched.value}:{qid}"] = row
            return rows

        def key(raw: str, scheme: str = scheme) -> Pid | None:
            return Pid.of(scheme, raw.rsplit(":", 1)[0])

        fetched = await batch(call, group, key, timeout)
        result.found.update(fetched.found)
        result.errors.update(fetched.errors)

    qids = [pid for pid in pids if scheme_of(pid) == "wikidata"]
    if qids:

        async def call(values: list[str]) -> dict[str, Any]:
            sparql = await client.sparql.query(
                _WIKIDATA_QID_QUERY % {"values": " ".join(f"wd:{v}" for v in values)}
            )
            rows: dict[str, Any] = {}
            for row in sparql.results.bindings if sparql.results else []:
                item = row.get("item")
                if item is None:
                    continue
                rows[item.value.rsplit("/", 1)[-1]] = row
            return rows

        fetched = await batch(call, qids, lambda raw: Pid.of("wikidata", raw), timeout)
        result.found.update(fetched.found)
        result.errors.update(fetched.errors)
    return result


async def _fetch_jufo(client: JufoClient, pids: list[Pid], timeout: float) -> Fetched:
    """Fetch JUFO channels by ISSN, upgrading hits to full channels when available."""

    async def one(pid: Pid) -> list[Any]:
        hits = await client.journals.by_issn(pid.value)
        if not hits:
            return []
        channels: list[Any] = []
        for hit in hits:
            if hit.jufo_id is None:
                continue
            try:
                channels.append(await client.channels.get(hit.jufo_id))
            except WithheldError:
                raise
            except NotFoundError:
                channels.append(hit)
        return channels

    return await per_pid(one, pids, timeout)


async def _fetch_jct(client: JctClient, pids: list[Pid], timeout: float) -> Fetched:
    """JCT agreements are sheet-based; returns no per-ISSN hits without a loaded sheet."""
    return Fetched()


async def _fetch_openapc(
    _client: ZenodoClient, _pids: list[Pid], _timeout: float
) -> Fetched:
    """OpenAPC is archive-based; returns no per-ISSN hits without a downloaded release."""
    return Fetched()


async def _fetch_re3data(
    client: Re3dataClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.repository.get(pid.value)]

    return await per_pid(one, pids, timeout)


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
        _ISSN | _OPENALEX_ID,
        OpenAlexClient,
        _fetch_openalex,
        adapters.openalex_venue,
    ),
    SourceSpec(
        "wikidata",
        KIND,
        _ISSN | _QID,
        WikidataClient,
        _fetch_wikidata,
        adapters.wikidata_venue,
    ),
    # Opt-in venue / repository sources (BC-74).
    SourceSpec("jufo", KIND, _ISSN, JufoClient, _fetch_jufo, jufo_venue, default=False),
    SourceSpec("jct", KIND, _ISSN, JctClient, _fetch_jct, jct_venue, default=False),
    SourceSpec(
        "openapc",
        KIND,
        _ISSN,
        ZenodoClient,
        _fetch_openapc,
        openapc_venue,
        default=False,
    ),
    SourceSpec(
        "re3data",
        KIND,
        frozenset({"re3data"}),
        Re3dataClient,
        _fetch_re3data,
        re3data_venue,
        default=False,
    ),
)

__all__ = ["KIND", "SPECS"]
