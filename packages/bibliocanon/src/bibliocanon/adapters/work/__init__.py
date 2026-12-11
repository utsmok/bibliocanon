"""One adapter per source: ``to_record(model, *, fetched_at, response_id)`` maps a typed client model to a :class:`~bibliocanon.record.SourceRecord`."""

from .oai import oai_work
from .oai_cerif import oai_cerif_record

__all__ = ["oai_cerif_record", "oai_work"]
