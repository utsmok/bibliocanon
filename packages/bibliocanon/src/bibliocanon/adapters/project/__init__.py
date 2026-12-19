"""One adapter per source: ``to_record(model, *, fetched_at, response_id)`` maps a typed client model of a project to a :class:`~bibliocanon.record.SourceRecord`."""

from . import crossref, nihreporter, nsfawards, openaire, openalex, raid, ukrigtr

__all__ = [
    "crossref",
    "nihreporter",
    "nsfawards",
    "openaire",
    "openalex",
    "raid",
    "ukrigtr",
]
