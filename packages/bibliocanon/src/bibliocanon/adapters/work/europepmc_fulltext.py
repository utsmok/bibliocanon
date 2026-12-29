"""Europe PMC JATS full text as :class:`~bibliocanon.record.SourceRecord`.

The document donates what only the full text states: ORCID iDs with ROR
affiliations and the corresponding-author flag, the reference list with
DOIs, funding, and keywords. Title, dates, and abstract stay with the
search record and the registration agency.
"""

from __future__ import annotations

from datetime import datetime

from bibliofabric.jats import JatsArticle, JatsContrib
from bibliofabric.references.models import ReferenceInput

from bibliocanon.model import Funding, Link, LinkKind, OrgRef, PersonRef, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import award_key, clean_text
from bibliocanon.work import WorkFacts, WorkRef

SOURCE = "europepmc_fulltext"

#: ``institution-id-type`` values of a funding source that name a registry
#: bibliocanon keeps.
_FUNDER_ID_SCHEMES = {"ror": "ror", "funder-id": "doi", "fundref": "doi"}


def _links(article: JatsArticle) -> list[Link]:
    """Every identifier the document declares names the article itself."""
    links: dict[tuple[str, str], Link] = {}
    for scheme in ("doi", "pmid", "pmcid"):
        if (pid := Pid.of(scheme, article.article_ids.get(scheme))) is not None:
            links.setdefault((pid.scheme, pid.value), Link(kind=LinkKind.SAME, pid=pid))
    return list(links.values())


def _affiliations(contrib: JatsContrib) -> list[OrgRef]:
    """The affiliations the contributor's cross-references point at."""
    orgs: dict[tuple[str | None, str | None], OrgRef] = {}
    for aff in contrib.affiliations:
        ror = Pid.of("ror", aff.ror)
        org = OrgRef(
            name=clean_text(aff.text), ror=ror.value if ror is not None else None
        )
        if org.name is not None or org.ror is not None:
            orgs.setdefault((org.ror, org.name), org)
    return list(orgs.values())


def _authors(article: JatsArticle) -> list[PersonRef] | None:
    people: list[PersonRef] = []
    for contrib in article.authors:
        if (name := clean_text(contrib.text)) is None:
            continue
        orcid = Pid.of("orcid", contrib.orcid)
        people.append(
            PersonRef(
                name=name,
                given=clean_text(contrib.given),
                family=clean_text(contrib.family),
                orcid=orcid.value if orcid is not None else None,
                corresponding=contrib.corresponding,
                affiliations=_affiliations(contrib),
            )
        )
    return people or None


def _references(references: list[ReferenceInput]) -> list[WorkRef] | None:
    refs: list[WorkRef] = []
    for reference in references:
        # The title keys a reference that carries no DOI; without it every
        # structured reference without one would merge into a single entry.
        doi = Pid.of("doi", reference.doi)
        refs.append(
            WorkRef(
                doi=doi.value if doi is not None else None,
                title=reference.title,
                first_author=reference.authors[0] if reference.authors else None,
                year=reference.year,
                venue=reference.venue,
                raw=reference.raw,
            )
        )
    return refs or None


def _funding(article: JatsArticle) -> list[Funding] | None:
    """One funder per award; a group without an award id names the funder alone."""
    funding: dict[tuple[str | None, str | None], Funding] = {}
    for group in article.funding:
        name = clean_text(group.funding_source)
        ids = [
            pid
            for kind, value in group.institution_ids.items()
            if (scheme := _FUNDER_ID_SCHEMES.get(kind)) is not None
            and (pid := Pid.of(scheme, value)) is not None
        ]
        for raw in group.award_ids or [None]:
            award = raw if raw is not None and award_key(raw) is not None else None
            funding.setdefault(
                (name, award),
                Funding(funder_name=name, funder_ids=ids, award=award),
            )
    return list(funding.values()) or None


def _keywords(article: JatsArticle) -> list[str] | None:
    keywords: list[str] = []
    for raw in article.keywords:
        if (text := clean_text(raw)) is not None and text not in keywords:
            keywords.append(text)
    return keywords or None


def to_record(
    article: JatsArticle, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one typed JATS document to a :class:`SourceRecord`."""
    pmcid = Pid.of("pmcid", article.article_ids.get("pmcid"))
    if pmcid is None:
        raise ValueError(f"Europe PMC full text without a PMCID: {article.doi}")
    return SourceRecord(
        source=SOURCE,
        record_id=pmcid.value,
        fetched_at=fetched_at,
        links=_links(article),
        facts=WorkFacts(
            authors=_authors(article),
            references=_references(article.references),
            funding=_funding(article),
            keywords=_keywords(article),
        ),
        response_id=response_id,
    )


__all__ = ["SOURCE", "to_record"]
