"""One adapter per source: ``to_record(model, *, fetched_at, response_id)`` maps a typed client model of a project to a :class:`~bibliocanon.record.SourceRecord`. ``ukrigtr.to_record`` takes a
:class:`~bibliocanon.adapters.project.ukrigtr.GtrProject` instead, because the Gateway to Research serves funds, persons, and organisations on sub-routes of the project."""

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
