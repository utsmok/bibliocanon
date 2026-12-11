"""One adapter per source: ``to_record(model, *, fetched_at, response_id)`` maps a typed client model to a :class:`~bibliocanon.record.SourceRecord`."""

from .oai import oai_work

__all__ = ["oai_work"]
