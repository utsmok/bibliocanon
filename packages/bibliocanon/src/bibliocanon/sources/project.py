"""Project sources: each looks projects up by award id, grant DOI, or its own id.

Every funder-specific source (NIH RePORTER, UKRI Gateway to Research, NSF
Award Search) answers only for awards of its funder: an ``award`` pid whose
funder part does not match is no answer, not a wrong hit. OpenAlex must
filter awards by funder and code together, because the code alone matches
awards of other funders (the lab trial looked up ``13681`` and got a SSHRC
grant instead of the NWO VENI grant). Crossref answers for grant DOIs
registered as ``grant`` works only.
"""

from __future__ import annotations

import re
from typing import Any

from bibliofabric.crossref import CrossrefClient
from bibliofabric.nihreporter import NihReporterClient
from bibliofabric.nihreporter.filters import ProjectFilters
from bibliofabric.nsfawards import NsfAwardsClient
from bibliofabric.openaire import OpenAireClient
from bibliofabric.openaire.filters import ProjectsFilters
from bibliofabric.openalex import OpenAlexClient
from bibliofabric.openalex.filters import AwardsFilters
from bibliofabric.raid import RaidClient, RaidFilters
from bibliofabric.ukrigtr import UkriGtrClient

from ..adapters.project import (
    crossref,
    nihreporter,
    nsfawards,
    openaire,
    openalex,
    raid,
    ukrigtr,
)
from ..model import EntityKind, Pid
from ..project import FUNDERS, award_code, funder_code
from .base import Fetched, SourceSpec, per_pid

KIND = EntityKind.PROJECT
_AWARD = frozenset({"award"})
_DOI = frozenset({"doi"})


def _award_parts(pid: Pid) -> tuple[str | None, str | None]:
    """Split an ``award`` pid into its funder code and award code."""
    funder, _, code = pid.value.partition("/")
    return funder or None, code or None


def _code_variants(code: str) -> list[str]:
    """The code as stored, plus the spaced forms sources publish.

    A lookup by the normalized code misses when the source stores spaces
    (``W 1219``, ``KICH1. LWV02.20.004``); the raw spacing is not on the pid,
    so the fetch retries the two spacings that cover these forms.
    """
    variants = [code]
    leading = re.sub(r"^([A-Za-z]{1,3})(?=\d)", r"\1 ", code)
    if leading != code:
        variants.append(leading)
    dotted = code.replace(".", ". ", 1)
    if dotted != code and dotted not in variants:
        variants.append(dotted)
    return variants


async def _fetch_openaire(
    client: OpenAireClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        if pid.scheme == "openaire":
            return [await client.projects.get(pid.value)]
        funder, code = _award_parts(pid)
        if code is None or funder is None:
            return []
        results: list[Any] = []
        for variant in _code_variants(code):
            page = await client.projects.search(
                filters=ProjectsFilters(code=variant), page_size=5
            )
            if page.results:
                results = page.results
                break
        return [
            project for project in results if _openaire_funder_code(project) == funder
        ]

    return await per_pid(one, pids, timeout)


def _openaire_funder_code(project: Any) -> str | None:
    """The funder code of the first funding entry the table knows."""
    for funding in project.fundings:
        code = funder_code(name=funding.short_name or None) or funder_code(
            name=funding.name or None
        )
        if code is not None:
            return code
    return None


async def _fetch_openalex(
    client: OpenAlexClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        if pid.scheme == "openalex":
            return [await client.awards.get(pid.value)]
        if pid.scheme == "doi":
            # OpenAlex indexes grant DOIs directly, so an award answers for
            # its own DOI without knowing the funder and code.
            page = await client.awards.search(
                filters=AwardsFilters(doi=pid.value), page_size=5
            )
            return [award for award in page.results if Pid.of("doi", award.doi) == pid]
        funder, code = _award_parts(pid)
        entry = next((f for f in FUNDERS if f.code == funder), None)
        if code is None or funder is None or entry is None or not entry.fundrefs:
            return []
        page = await client.awards.search(
            filters=AwardsFilters(
                funder_award_id=code, funder_doi=list(entry.fundrefs)
            ),
            page_size=5,
        )
        return [
            award
            for award in page.results
            if award.funder is not None
            and funder_code(
                fundref=award.funder.doi,
                ror=award.funder.ror,
                name=award.funder.display_name,
            )
            == funder
        ]

    return await per_pid(one, pids, timeout)


async def _fetch_crossref(
    client: CrossrefClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        work = await client.works.get(pid.value)
        return [work] if (work.type or "") == "grant" else []

    return await per_pid(one, pids, timeout)


async def _fetch_nihreporter(
    client: NihReporterClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        funder, code = _award_parts(pid)
        if funder != "NIH" or code is None:
            return []
        page = await client.projects.search(
            filters=ProjectFilters(project_nums=[code]), page_size=10
        )
        return [project for project in page.results if _nih_code(project) == code]

    return await per_pid(one, pids, timeout)


def _nih_code(project: Any) -> str | None:
    core = project.core_project_num or project.project_num
    return None if core is None else award_code("NIH", core)


async def _fetch_ukrigtr(
    client: UkriGtrClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        funder, code = _award_parts(pid)
        if funder != "UKRI" or code is None:
            return []
        page = await client.projects.search(query=code, page_size=10)
        found: list[Any] = []
        for project in page.results:
            if not project.id:
                continue
            references = [
                reference
                for entry in (
                    project.identifiers.identifier if project.identifiers else []
                )
                if (reference := entry.value) is not None
                and award_code("UKRI", reference) == code
            ]
            if not references:
                continue
            funds = await client.projects.funds(project.id)
            persons = await client.projects.persons(project.id)
            organisations = await client.projects.organisations(project.id)
            found.append(
                ukrigtr.GtrProject(
                    project=project,
                    funds=list(funds.results),
                    persons=list(persons.results),
                    organisations=list(organisations.results),
                )
            )
        return found

    return await per_pid(one, pids, timeout)


async def _fetch_nsfawards(
    client: NsfAwardsClient, pids: list[Pid], timeout: float
) -> Fetched:
    async def one(pid: Pid) -> list[Any]:
        funder, code = _award_parts(pid)
        if funder != "NSF" or code is None:
            return []
        # A missing id answers HTTP 200 with an empty envelope; the client
        # raises NotFoundError, which per_pid counts as no answer.
        return [await client.awards.get(code)]

    return await per_pid(one, pids, timeout)


async def _fetch_raid(client: RaidClient, pids: list[Pid], timeout: float) -> Fetched:
    """One filter request per handle; a malformed handle answers empty."""

    async def one(pid: Pid) -> list[Any]:
        page = await client.raids.search(filters=RaidFilters(raid=pid.value))
        return list(page.results)

    return await per_pid(one, pids, timeout)


SPECS: tuple[SourceSpec, ...] = (
    SourceSpec(
        "nihreporter",
        KIND,
        _AWARD,
        NihReporterClient,
        _fetch_nihreporter,
        nihreporter.to_record,
    ),
    SourceSpec(
        "ukrigtr", KIND, _AWARD, UkriGtrClient, _fetch_ukrigtr, ukrigtr.to_record
    ),
    SourceSpec(
        "nsfawards",
        KIND,
        _AWARD,
        NsfAwardsClient,
        _fetch_nsfawards,
        nsfawards.to_record,
    ),
    SourceSpec(
        "crossref", KIND, _DOI, CrossrefClient, _fetch_crossref, crossref.to_record
    ),
    SourceSpec(
        "openaire",
        KIND,
        frozenset({"award", "openaire"}),
        OpenAireClient,
        _fetch_openaire,
        openaire.to_record,
    ),
    SourceSpec(
        "openalex",
        KIND,
        frozenset({"award", "openalex", "doi"}),
        OpenAlexClient,
        _fetch_openalex,
        openalex.to_record,
    ),
    SourceSpec(
        "raid", KIND, frozenset({"raid"}), RaidClient, _fetch_raid, raid.to_record
    ),
)

__all__ = ["KIND", "SPECS"]
