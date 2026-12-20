"""Person sources: each looks a person up by ORCID iD, or by another scheme Wikidata answers for."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from bibliofabric.lobidgnd import LobidGndClient
from bibliofabric.openaire import OpenAireClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.openalex.filters import AuthorsFilters
from bibliofabric.orcid import OrcidClient
from bibliofabric.viaf import ViafClient
from bibliofabric.wikidata import WikidataClient

from ..adapters.person import openaire, openalex, orcid, wikidata
from ..adapters.person.opt_in import lobidgnd_person, viaf_person
from ..model import EntityKind, Pid
from .base import Fetched, SourceSpec, _within, batch, per_pid

logger = logging.getLogger(__name__)

KIND = EntityKind.PERSON
_ORCID = frozenset({"orcid"})
_OPENALEX_IDS = frozenset({"orcid", "openalex"})
_WIKIDATA = frozenset({"orcid", "isni", "viaf", "gnd", "scopus", "wikidata"})

# Wikidata property per lookup scheme. ORCID sits on P496; P1153 is Scopus.
# P4012 is Semantic Scholar, not Scopus, so it binds to ``s2`` and never
# answers a Scopus lookup.
_WIKIDATA_PROPERTY = {
    "orcid": "P496",
    "isni": "P213",
    "viaf": "P214",
    "gnd": "P227",
    "scopus": "P1153",
}

_WIKIDATA_QUERY = """
SELECT ?key ?item ?itemLabel ?givenLabel ?familyLabel ?orcid ?isni ?viaf ?gnd
       ?scopus ?s2 ?website ?employer ?employerLabel ?ror ?educated ?educatedLabel ?educatedRor
WHERE {{
  {keys}
  OPTIONAL {{ ?item wdt:P496 ?orcid }}
  OPTIONAL {{ ?item wdt:P213 ?isni }}
  OPTIONAL {{ ?item wdt:P214 ?viaf }}
  OPTIONAL {{ ?item wdt:P227 ?gnd }}
  OPTIONAL {{ ?item wdt:P1153 ?scopus }}
  OPTIONAL {{ ?item wdt:P4012 ?s2 }}
  OPTIONAL {{ ?item wdt:P856 ?website }}
  OPTIONAL {{ ?item wdt:P735 ?given . ?given rdfs:label ?givenLabel . FILTER(LANG(?givenLabel) = "en") }}
  OPTIONAL {{ ?item wdt:P734 ?family . ?family rdfs:label ?familyLabel . FILTER(LANG(?familyLabel) = "en") }}
  OPTIONAL {{
    ?item wdt:P108 ?employer .
    ?employer rdfs:label ?employerLabel . FILTER(LANG(?employerLabel) = "en")
    OPTIONAL {{ ?employer wdt:P6782 ?ror }}
  }}
  OPTIONAL {{
    ?item wdt:P69 ?educated .
    ?educated rdfs:label ?educatedLabel . FILTER(LANG(?educatedLabel) = "en")
    OPTIONAL {{ ?educated wdt:P6782 ?educatedRor }}
  }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}
"""

_PROPERTY_KEYS = "VALUES ?key {{ {values} }}\n  ?item wdt:{property} ?key"
_QID_KEYS = "VALUES ?item {{ {values} }}\n  BIND(?item AS ?key)"
_QID_SHAPE = re.compile(r"^Q\d+$")
_WIKIDATA_CHUNK = 100

# The OpenAlex OR filter holds at most 100 values; stay well below it.
_OPENALEX_CHUNK = 50
_OPENALEX_MAX_PAGES = 25
"""Safety cap on ORCID search pages: 50 ORCIDs never have 2,500 profiles."""


def _orcid(raw: str) -> Pid | None:
    return Pid.of("orcid", raw)


async def _fetch_orcid(client: OrcidClient, pids: list[Pid], timeout: float) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.records.get(pid.value)]

    return await per_pid(one, pids, timeout)


async def _fetch_openalex(
    client: OpenAlexClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Ask by ORCID (paginated, one profile is one record) or by A-id.

    An ORCID often maps to more than one OpenAlex author (an upstream split);
    every profile comes back as its own record, and they cluster on the
    ORCID they share. The search pages through every profile, so nothing
    past the first page is dropped.
    """
    result = Fetched()
    for start in range(0, len(pids), _OPENALEX_CHUNK):
        chunk = list(pids[start : start + _OPENALEX_CHUNK])
        if chunk[0].scheme == "openalex":
            await _collect_ids(client, chunk, result, timeout)
            continue
        query = "|".join(pid.value for pid in chunk)
        own = {pid.value: pid for pid in chunk}
        cursor: str | None = "*"
        pages = 0
        try:
            while cursor:
                page = await _within(
                    client.authors.search(
                        filters=AuthorsFilters(orcid=query),
                        page_size=100,
                        cursor=cursor,
                    ),
                    timeout,
                )
                for author in page.results:
                    raw = author.orcid
                    if raw is None and author.ids is not None:
                        raw = author.ids.orcid
                    pid = Pid.of("orcid", raw)
                    if pid is None or pid.value not in own:
                        logger.warning(
                            "OpenAlex author %s carries no usable ORCID; skipped",
                            author.id,
                        )
                        continue
                    result.found.setdefault(own[pid.value], []).append(author)
                cursor = page.next_cursor or None
                pages += 1
                if pages >= _OPENALEX_MAX_PAGES:
                    logger.warning(
                        "OpenAlex ORCID search still paging after %d pages; "
                        "stopping with %d profiles",
                        pages,
                        sum(len(v) for v in result.found.values()),
                    )
                    break
        except Exception as error:  # noqa: BLE001
            result.errors.update(dict.fromkeys(chunk, error))
    return result


async def _collect_ids(
    client: OpenAlexClient, pids: list[Pid], result: Fetched, timeout: float
) -> None:
    """Fetch author profiles by their OpenAlex A-ids."""
    try:
        found = await _within(
            client.authors.batch_get([pid.value for pid in pids]), timeout
        )
    except Exception as error:  # noqa: BLE001
        result.errors.update(dict.fromkeys(pids, error))
        return
    wanted = {pid.value: pid for pid in pids}
    for raw, author in found.items():
        pid = wanted.get(raw)
        if pid is not None:
            result.found.setdefault(pid, []).append(author)


async def _fetch_openaire(
    client: OpenAireClient, pids: list[Pid], timeout: float
) -> Fetched:
    return await batch(client.persons.batch_get_by_orcid, pids, _orcid, timeout)


def _by_scheme(pids: list[Pid]) -> list[tuple[str, list[Pid]]]:
    by_scheme: dict[str, list[Pid]] = {}
    for pid in pids:
        by_scheme.setdefault(pid.scheme, []).append(pid)
    return list(by_scheme.items())


def _sparql_escape(value: str) -> str:
    """Escape backslashes and double quotes for a SPARQL string literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


async def _fetch_wikidata(
    client: WikidataClient, pids: list[Pid], timeout: float
) -> Fetched:
    """Chunked SPARQL queries per lookup scheme, with per-chunk error isolation."""
    result = Fetched()

    async def run(scheme: str, chunk: list[Pid]) -> None:
        if scheme == "wikidata":
            valid: list[Pid] = []
            for pid in chunk:
                if _QID_SHAPE.fullmatch(pid.value):
                    valid.append(pid)
                else:
                    result.errors[pid] = ValueError(
                        f"Invalid Wikidata QID: {pid.value!r}"
                    )
            if not valid:
                return
            chunk = valid
            keys = _QID_KEYS.format(values=" ".join(f"wd:{pid.value}" for pid in chunk))
        elif (property := _WIKIDATA_PROPERTY.get(scheme)) is not None:
            keys = _PROPERTY_KEYS.format(
                values=" ".join(f'"{_sparql_escape(pid.value)}"' for pid in chunk),
                property=property,
            )
        else:
            logger.debug("no Wikidata property to look %s values up by", scheme)
            return
        query = _WIKIDATA_QUERY.format(keys=keys)
        try:
            answer = await _within(client.sparql.query(query), timeout)
            rows = answer.results.bindings if answer.results is not None else []
            wanted = {pid.value: pid for pid in chunk}
            by_item: dict[tuple[str, str], list[Any]] = {}
            for row in rows:
                key = row.get("key")
                item = row.get("item")
                if key is None or item is None:
                    continue
                value = key.value
                if scheme == "wikidata":
                    value = value.rsplit("/", 1)[-1]
                pid = wanted.get(value)
                if pid is None:
                    continue
                by_item.setdefault((pid.value, item.value), []).append(row)
            for (value, _), item_rows in by_item.items():
                person = wikidata.person_from_rows(item_rows)
                if person is not None:
                    result.found.setdefault(wanted[value], []).append(person)
        except Exception as error:  # noqa: BLE001
            result.errors.update(dict.fromkeys(chunk, error))

    tasks = [
        run(scheme, group[start : start + _WIKIDATA_CHUNK])
        for scheme, group in _by_scheme(pids)
        for start in range(0, len(group), _WIKIDATA_CHUNK)
    ]
    await asyncio.gather(*tasks)
    return result


async def _fetch_viaf(client: ViafClient, pids: list[Pid], timeout: float) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.clusters.get(pid.value)]

    return await per_pid(one, pids, timeout)


async def _fetch_lobidgnd(
    client: LobidGndClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.authorities.get(pid.value)]

    return await per_pid(one, pids, timeout)


SPECS: tuple[SourceSpec, ...] = (
    SourceSpec("orcid", KIND, _ORCID, OrcidClient, _fetch_orcid, orcid.to_record),
    SourceSpec(
        "openaire", KIND, _ORCID, OpenAireClient, _fetch_openaire, openaire.to_record
    ),
    SourceSpec(
        "openalex",
        KIND,
        _OPENALEX_IDS,
        OpenAlexClient,
        _fetch_openalex,
        openalex.to_record,
    ),
    SourceSpec(
        "wikidata",
        KIND,
        _WIKIDATA,
        WikidataClient,
        _fetch_wikidata,
        wikidata.to_record,
    ),
    # Opt-in person sources (BC-74).
    SourceSpec(
        "viaf",
        KIND,
        frozenset({"viaf"}),
        ViafClient,
        _fetch_viaf,
        viaf_person,
        default=False,
    ),
    SourceSpec(
        "lobidgnd",
        KIND,
        frozenset({"gnd"}),
        LobidGndClient,
        _fetch_lobidgnd,
        lobidgnd_person,
        default=False,
    ),
)

__all__ = ["KIND", "SPECS"]
