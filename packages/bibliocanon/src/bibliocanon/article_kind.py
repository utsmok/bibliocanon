"""The role of a work, apart from its form.

:class:`~bibliocanon.work.WorkType` says what a work is (an article, a
preprint, a book). :class:`ArticleKind` says what its text does: report
research, survey it, correct it.
"""

from __future__ import annotations

from enum import StrEnum

from .vocab import text_key


class ArticleKind(StrEnum):
    """The role a work plays in scholarly communication.

    The form of a work (:class:`~bibliocanon.work.WorkType`, such as
    preprint or book) says what it is; the kind says what it does. ``None``
    on a work means that no source stated the role.
    """

    RESEARCH = "research"
    """Reports new results."""
    REVIEW = "review"
    """Surveys published work."""
    CASE_REPORT = "case-report"
    GUIDELINE = "guideline"
    COMMENT = "comment"
    """Discusses one work that is already published."""
    LETTER = "letter"
    """A letter to the editor about work that is already published."""
    EDITORIAL = "editorial"
    NEWS = "news"
    CORRECTION = "correction"
    """An erratum, a corrigendum, or a retraction notice."""
    OTHER = "other"
    """A stated type that names none of the other roles."""


#: Labels that several sources share for a kind of work: the ``dc:type``
#: values of OAI-PMH records (the ``info:eu-repo/semantics`` vocabulary),
#: DataCite ``resourceType`` labels, and COAR resource types by URI.
#: COAR resource types: https://vocabularies.coar-repositories.org/resource_types/
_LABELS: dict[str, ArticleKind] = {
    "journal article": ArticleKind.RESEARCH,
    "journal articles": ArticleKind.RESEARCH,
    "info:eu-repo/semantics/article": ArticleKind.RESEARCH,
    "info:eu-repo/semantics/contributiontoperiodical": ArticleKind.RESEARCH,
    "preprint": ArticleKind.RESEARCH,
    "preprints": ArticleKind.RESEARCH,
    "info:eu-repo/semantics/preprint": ArticleKind.RESEARCH,
    "http://purl.org/coar/resource_type/c_6501": ArticleKind.RESEARCH,  # journal article
    "http://purl.org/coar/resource_type/c_2df8fbb1": ArticleKind.RESEARCH,  # research article
    "http://purl.org/coar/resource_type/c_5794": ArticleKind.RESEARCH,  # conference paper
    "http://purl.org/coar/resource_type/c_18cp": ArticleKind.RESEARCH,  # conference paper not in proceedings
    "http://purl.org/coar/resource_type/c_816b": ArticleKind.RESEARCH,  # preprint
    "http://purl.org/coar/resource_type/c_dcae04bc": ArticleKind.REVIEW,  # review article
    "http://purl.org/coar/resource_type/c_efa0": ArticleKind.REVIEW,  # review
    "http://purl.org/coar/resource_type/c_b239": ArticleKind.EDITORIAL,
    "http://purl.org/coar/resource_type/c_545b": ArticleKind.LETTER,  # letter to the editor
    "http://purl.org/coar/resource_type/D97F-VB57": ArticleKind.COMMENT,  # commentary
    "http://purl.org/coar/resource_type/c_998f": ArticleKind.NEWS,  # newspaper article
    "http://purl.org/coar/resource_type/c_7acd": ArticleKind.CORRECTION,  # corrigendum
}

_LABEL_KEYS = {text_key(label): kind for label, kind in _LABELS.items()}


def kind_from_label(raw: str | None) -> ArticleKind | None:
    """The kind a label names, lowercased and without punctuation; ``None``
    when it names none.

    A match is inferred evidence. These labels come from vocabularies that
    do not separate research from the other roles (a DataCite ``Journal
    Article`` can be a letter), so the adapter marks the kind as approximate.
    """
    return _LABEL_KEYS.get(text_key(raw))


__all__ = ["ArticleKind", "kind_from_label"]
