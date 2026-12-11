"""Person sources: each looks a person up by ORCID iD, or by another scheme Wikidata answers for."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from bibliofabric.openaire import OpenAireClient
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.openalex.filters import AuthorsFilters
from bibliofabric.orcid import OrcidClient
from bibliofabric.wikidata import WikidataClient

from ..adapters.person import openaire, openalex, orcid, wikidata
from ..model import EntityKind, Pid
from .base import Fetched, SourceSpec, batch, per_pid

logger = logging.getLogger(__name__)

KIND = EntityKind.PERSON
_ORCID = frozenset({"orcid"})
_WIKIDATA = frozenset({"orcid", "isni", "viaf", "gnd", "scopus"})

# Wikidata property per lookup scheme; Scopus sits on P1153 or P4012, so the
# query unions both for the lookup key.
_WIKIDATA_PROPERTY = {
    "orcid": "P496",
    "isni": "P213",
    "viaf": "P214",
    "gnd": "P227",
    "scopus": "P1153",
}

_WIKIDATA_QUERY = """
SELECT ?key ?item ?itemLabel ?givenLabel ?familyLabel ?isni ?viaf ?gnd
       ?scopus ?website ?employer ?employerLabel ?ror ?educated ?educatedLabel ?educatedRor
WHERE {{
  VALUES ?key {{ {values} }}
  {{ ?item wdt:{property} ?key }}
  UNION {{ ?item wdt:P4012 ?key }}
  OPTIONAL {{ ?item wdt:P213 ?isni }}
  OPTIONAL {{ ?item wdt:P214 ?viaf }}
  OPTIONAL {{ ?item wdt:P227 ?gnd }}
  OPTIONAL {{ ?item wdt:P1153 ?scopus }}
  OPTIONAL {{ ?item wdt:P4012 ?scopus }}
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

# The OpenAlex OR filter holds at most 100 values; stay well below it.
_OPENALEX_CHUNK = 50


def _orcid(raw: str) -> Pid | None:
    return Pid.of("orcid", raw)


async def _fetch_orcid(client: OrcidClient, pids: list[Pid]) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        return [await client.records.get(pid.value)]

    return await per_pid(one, pids)


async def _fetch_openalex(client: OpenAlexClient, pids: list[Pid]) -> Fetched:
    """Ask authors by ORCID in OR batches; one profile is one record.

    An ORCID often maps to more than one OpenAlex author (an upstream split);
    every profile comes back as its own record, and they cluster on the
    ORCID they share.
    """
    result = Fetched()
    for start in range(0, len(pids), _OPENALEX_CHUNK):
        chunk = pids[start : start + _OPENALEX_CHUNK]
        query = "|".join(pid.value for pid in chunk)
        try:
            page = await client.authors.search(filters=AuthorsFilters(orcid=query))
        except Exception as error:  # noqa: BLE001
            result.errors.update(dict.fromkeys(chunk, error))
            continue
        own = {pid.value: pid for pid in chunk}
        for author in page.results:
            raw = author.orcid
            if raw is None and author.ids is not None:
                raw = author.ids.orcid
            pid = Pid.of("orcid", raw)
            if pid is None or pid.value not in own:
                logger.warning(
                    "OpenAlex author %s carries no usable ORCID; skipped", author.id
                )
                continue
            result.found.setdefault(own[pid.value], []).append(author)
    return result


async def _fetch_openaire(client: OpenAireClient, pids: list[Pid]) -> Fetched:
    return await batch(client.persons.batch_get_by_orcid, pids, _orcid)


def _by_scheme(pids: list[Pid]) -> list[tuple[str, list[Pid]]]:
    by_scheme: dict[str, list[Pid]] = {}
    for pid in pids:
        by_scheme.setdefault(pid.scheme, []).append(pid)
    return list(by_scheme.items())


async def _fetch_wikidata(client: WikidataClient, pids: list[Pid]) -> Fetched:
    """One SPARQL query per lookup scheme, over a VALUES list of its values."""
    result = Fetched()

    async def run(scheme: str, group: list[Pid]) -> None:
        if scheme not in _WIKIDATA_PROPERTY:
            logger.debug("no Wikidata property to look %s values up by", scheme)
            return
        query = _WIKIDATA_QUERY.format(
            values=" ".join(f'"{pid.value}"' for pid in group),
            property=_WIKIDATA_PROPERTY[scheme],
        )
        answer = await client.sparql.query(query)
        rows = answer.results.bindings if answer.results is not None else []
        wanted = {pid.value: pid for pid in group}
        by_item: dict[tuple[str, str], list[Any]] = {}
        for row in rows:
            key = row.get("key")
            item = row.get("item")
            if key is None or item is None:
                continue
            pid = wanted.get(key.value)
            if pid is None:
                continue
            by_item.setdefault((pid.value, item.value), []).append(row)
        for (value, _), item_rows in by_item.items():
            person = wikidata.person_from_rows(item_rows)
            if person is not None:
                result.found.setdefault(wanted[value], []).append(person)

    await asyncio.gather(*(run(scheme, group) for scheme, group in _by_scheme(pids)))
    return result


SPECS: tuple[SourceSpec, ...] = (
    SourceSpec("orcid", KIND, _ORCID, OrcidClient, _fetch_orcid, orcid.to_record),
    SourceSpec(
        "openaire", KIND, _ORCID, OpenAireClient, _fetch_openaire, openaire.to_record
    ),
    SourceSpec(
        "openalex", KIND, _ORCID, OpenAlexClient, _fetch_openalex, openalex.to_record
    ),
    SourceSpec(
        "wikidata",
        KIND,
        _WIKIDATA,
        WikidataClient,
        _fetch_wikidata,
        wikidata.to_record,
    ),
)

__all__ = ["KIND", "SPECS"]
