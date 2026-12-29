"""Which relations make a deposit the material of the work it names."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from .model import Pid

PART_RELATIONS = ("IsPartOf", "HasPart")
"""DataCite relations that make the named work the container of the record."""

SUPPLEMENT_RELATIONS = (
    "IsSupplementTo",
    "IsSupplementedBy",
    "IsDescribedBy",
    "IsDocumentedBy",
)
"""DataCite relations that make the record material of the named work."""

OWNED_RELATIONS = frozenset(PART_RELATIONS) | frozenset(SUPPLEMENT_RELATIONS)
"""The relations by which a deposit's own record says that the work it names
is the work the deposit belongs to.

An allowlist, because DataCite has about 40 relation types and most of them
name somebody's work *about* a record. A 2024 figshare deposit by an
unrelated author, "Processed and extracted T cell scRNA-seq lung
adenocarcinoma datasets", ``IsDerivedFrom`` three papers, and each paper
treated it as its own supplement. The inverse pair (``IsSupplementedBy``,
``HasPart``) stays in: depositors read the relation backwards often enough
that refusing it loses real supplements.
"""


def owned_relation(relation_type: str | None) -> str | None:
    """The relation when ``relation_type`` says that the work a record names
    is the work the record belongs to; ``None`` for every other relation."""
    return relation_type if relation_type in OWNED_RELATIONS else None


#: The one paper-typed record that is routinely a supplementary file: figshare's
#: item type "Journal contribution", as its general and its specific type.
SUPPLEMENT_DOCUMENT_TYPE = ("journalarticle", "journalcontribution")

#: Relations that make the record a copy or a version of the work it names.
SAME_WORK_RELATIONS = frozenset(
    {
        "IsIdenticalTo",
        "IsVersionOf",
        "HasVersion",
        "IsNewVersionOf",
        "IsPreviousVersionOf",
        "IsVariantFormOf",
        "IsOriginalFormOf",
    }
)


def _type_key(raw: str | None) -> str:
    """A type label as letters only, so ``Journal contribution`` and
    ``Journal-Contribution`` compare equal."""
    return re.sub(r"[^a-z]", "", (raw or "").lower())


def _doi(raw: Any) -> str | None:
    pid = Pid.of("doi", None if raw is None else str(raw))
    return pid.value if pid is not None else None


def is_supplement_document(
    resource_type_general: str | None,
    resource_type: str | None,
    related: Iterable[tuple[str | None, str | None]],
) -> bool:
    """Whether a record typed ``JournalArticle`` is a supplement document.

    Publishers pick figshare's item type "Journal contribution" for a
    supplement that is a Word or PDF document, and figshare exports it to
    DataCite as ``JournalArticle``, so the general type alone types 787,356
    supplements as articles (2026-11). The exception stays narrow, because
    the same label is also what an author picks when depositing the
    manuscript itself: the record must say ``IsSupplementTo`` another work,
    and it must not also call itself a copy or a version of that work.

    ``related`` holds the record's ``(relation type, related identifier)``
    pairs.
    """
    if (_type_key(resource_type_general), _type_key(resource_type)) != (
        SUPPLEMENT_DOCUMENT_TYPE
    ):
        return False
    pairs = [(relation or "", identifier) for relation, identifier in related]
    supplements = {
        doi
        for relation, identifier in pairs
        if relation == "IsSupplementTo" and (doi := _doi(identifier))
    }
    if not supplements:
        return False
    return not any(
        relation in SAME_WORK_RELATIONS and _doi(identifier) in supplements
        for relation, identifier in pairs
    )


#: Dryad's own words for the related work that is the dataset's paper.
DRYAD_OWN_WORK = ("primary_article", "preprint")


def dryad_owned_relation(
    related_works: Iterable[Mapping[str, Any]], article: str
) -> str | None:
    """The relationship by which Dryad's ``relatedWorks`` names ``article``
    as the paper the dataset belongs to, or ``None``.

    Dryad registers every related paper with DataCite as ``IsCitedBy``, its
    own paper included, so only this list tells the dataset's paper from a
    paper that cites the data. ``primary_article`` and ``preprint`` are the
    dataset's own paper. ``article`` is one only when it stands alone and no
    ``primary_article`` is listed: beside a ``primary_article`` it is another
    paper that cites the data, and alone it is how a depositor who skipped
    the "primary" tick box names their paper.
    """
    needle = _doi(article)
    if needle is None:
        return None
    works = [
        (str(work.get("relationship") or "").strip().lower(), work.get("identifier"))
        for work in related_works
    ]
    own = [work for work in works if work[0] in DRYAD_OWN_WORK]
    articles = [work for work in works if work[0] == "article"]
    if len(articles) == 1 and not any(kind == "primary_article" for kind, _ in works):
        own += articles
    return next((kind for kind, identifier in own if _doi(identifier) == needle), None)


__all__ = [
    "DRYAD_OWN_WORK",
    "OWNED_RELATIONS",
    "PART_RELATIONS",
    "SUPPLEMENT_DOCUMENT_TYPE",
    "SUPPLEMENT_RELATIONS",
    "dryad_owned_relation",
    "is_supplement_document",
    "owned_relation",
]
