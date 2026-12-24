"""arXiv query API entries as :class:`~bibliocanon.record.SourceRecord`.

The arXiv API answers one id per request and gives no journal, no license,
and no bibliographic metrics: the record carries the title, the authors,
the abstract, the version dates, and the links back to the arXiv id, the
versioned id, and a DOI when the published version registered one.
"""

from __future__ import annotations

from datetime import datetime

from bibliofabric.arxiv import ArxivEntry

from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import Link, LinkKind, PartialDate, PersonRef, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.vocab import clean_text, split_name
from bibliocanon.work import Location, LocationKind, WorkFacts, WorkType

SOURCE = "arxiv"


def to_record(
    model: ArxivEntry, *, fetched_at: datetime, response_id: int | None = None
) -> SourceRecord:
    """Map one arXiv entry to a :class:`SourceRecord`."""
    arxiv_id = model.arxiv_id
    if arxiv_id is None:
        raise ValueError("arXiv entry without an id")
    facts = WorkFacts(
        title=clean_text(model.title),
        type=WorkType.PREPRINT,
        article_kind=ArticleKind.RESEARCH,
        article_kind_approximate=True,
        issued=PartialDate.parse(model.published.date().isoformat())
        if model.published is not None
        else None,
        abstract=clean_text(model.summary),
        authors=[
            PersonRef(name=name, given=given, family=family)
            for name in model.author_names
            if name is not None
            for given, family in [split_name(name)]
        ]
        or None,
        keywords=model.categories or None,
        locations=[Location(url=model.pdf_url, pdf=True, kind=LocationKind.PREPRINT)]
        if model.pdf_url is not None
        else None,
        is_oa=True,
    )
    links: list[Link] = []
    for raw in (arxiv_id, model.versioned_id):
        pid = Pid.of("arxiv", raw)
        if pid is not None and pid not in (link.pid for link in links):
            links.append(Link(kind=LinkKind.SAME, pid=pid))
    if (doi := Pid.of("doi", model.doi)) is not None:
        links.append(Link(kind=LinkKind.SAME, pid=doi))
    record_pid = Pid.of("arxiv", arxiv_id)
    return SourceRecord(
        source=SOURCE,
        record_id=record_pid.value if record_pid is not None else arxiv_id,
        fetched_at=fetched_at,
        links=links,
        facts=facts,
        response_id=response_id,
    )


__all__ = ["SOURCE", "to_record"]
