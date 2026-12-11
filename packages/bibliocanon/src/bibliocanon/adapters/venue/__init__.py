"""One adapter per venue source: ``to_record(model, *, fetched_at, response_id)`` maps a typed client model to a :class:`~bibliocanon.record.SourceRecord`."""

from .crossref import crossref_venue
from .doaj import doaj_venue
from .issn import PortalRecord, issn_venue
from .oai import oai_venue
from .openalex import HostOrg, OpenAlexSource, openalex_venue
from .wikidata import wikidata_venue

__all__ = [
    "HostOrg",
    "OpenAlexSource",
    "PortalRecord",
    "crossref_venue",
    "doaj_venue",
    "issn_venue",
    "oai_venue",
    "openalex_venue",
    "wikidata_venue",
]
