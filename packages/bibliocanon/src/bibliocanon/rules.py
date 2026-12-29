"""Fusion rules that facts models attach to their fields, and the source policy.

A canonical field declares how sources combine with ``Annotated`` metadata::

    title: Annotated[str | None, authority(compare_text)] = None

The generic fusion in :mod:`bibliocanon.fusion` reads that metadata, so a new
entity kind needs a facts model, not new fusion code. A field whose merge
needs more than a key (work authors, funding) names a ``fuser``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from typing import TYPE_CHECKING, Any

from .model import (
    Amount,
    ConflictLevel,
    EntityKind,
    FieldProvenance,
    OrgRef,
    PartialDate,
    PersonRef,
    Strategy,
    Topic,
)
from .vocab import text_key

if TYPE_CHECKING:
    from .record import SourceRecord

type Comparator = Callable[[list[Any]], ConflictLevel]
type Fuser = Callable[
    [Sequence[SourceRecord], FusionPolicy, str],
    tuple[Any, FieldProvenance | None],
]


type Check = Callable[[Any], str | None]


@dataclass(frozen=True)
class Rule:
    """How one canonical field combines across sources."""

    strategy: Strategy
    compare: Comparator | None = None
    """``authority`` fields: classifies how far the sources' values differ."""
    key: Callable[[Any], Hashable] | None = None
    """``union`` fields: two items with the same key are one item."""
    fuser: Fuser | None = None
    """A function that fuses the field itself, for merges a key cannot express."""
    follows: str | None = None
    """Take the value from the record that won this other field."""
    check: Check | None = None
    """``authority`` fields: the reason a source value is unusable, or
    ``None`` when it is fine. A rejected value is kept in the provenance
    with its reason and never becomes the canonical value."""


def compare_equal(values: list[Any]) -> ConflictLevel:
    """Values that differ after trimming and case folding conflict."""
    keys = {str(value).strip().casefold() for value in values}
    return ConflictLevel.NONE if len(keys) == 1 else ConflictLevel.CONFLICT


def texts_agree(left: str, right: str) -> bool:
    """Whether two texts match after normalization, or one starts with the other."""
    a, b = text_key(left), text_key(right)
    return a == b or (bool(a) and bool(b) and (a.startswith(b) or b.startswith(a)))


def compare_text(values: list[Any]) -> ConflictLevel:
    """Titles and other texts: equal or prefix after normalization agrees."""
    agree = all(texts_agree(a, b) for a, b in combinations(values, 2))
    return ConflictLevel.NONE if agree else ConflictLevel.CONFLICT


def compare_labels(values: list[Any]) -> ConflictLevel:
    """Names that label an entity whose identity lies elsewhere: a mismatch is minor."""
    level = compare_text(values)
    return ConflictLevel.MINOR if level is ConflictLevel.CONFLICT else level


def _same_to_precision(coarse: PartialDate, fine: PartialDate) -> bool:
    """Whether ``coarse`` agrees with ``fine`` at the coarser date's precision."""
    if coarse.year != fine.year:
        return False
    if coarse.month is None or fine.month is None:
        return True
    if coarse.month != fine.month:
        return False
    return coarse.day is None or fine.day is None or coarse.day == fine.day


def compare_dates(values: list[PartialDate]) -> ConflictLevel:
    """One year apart (online and print) is minor; more is a conflict.

    A coarser statement that agrees with a finer one (``2024`` against
    ``2024-03-15``) is no conflict: the sources name the same date at
    different precisions.
    """
    if all(_same_to_precision(a, b) for a, b in combinations(values, 2)):
        return ConflictLevel.NONE
    years = {value.year for value in values}
    if max(years) - min(years) > 1:
        return ConflictLevel.CONFLICT
    if len(years) > 1 or len({str(value) for value in values}) > 1:
        return ConflictLevel.MINOR
    return ConflictLevel.NONE


def compare_never(_values: list[Any]) -> ConflictLevel:
    """Values that differ by nature (abstracts, descriptions) never conflict."""
    return ConflictLevel.NONE


def authority(compare: Comparator = compare_equal, check: Check | None = None) -> Rule:
    """Take the value of the best-ranked source that has one; ``check``
    rejects values that cannot be right whatever the other sources say."""
    return Rule(Strategy.AUTHORITY, compare=compare, check=check)


def union(key: Callable[[Any], Hashable] | None = None) -> Rule:
    """Merge every source's items; ``key`` decides which items are one."""
    return Rule(Strategy.UNION, key=key)


def custom(strategy: Strategy, fuser: Fuser) -> Rule:
    """Fuse the field with ``fuser``."""
    return Rule(strategy, fuser=fuser)


def follows(other: str) -> Rule:
    """Take the value from the record whose ``other`` field won."""
    return Rule(Strategy.AUTHORITY, follows=other)


_DOI_RESOLVER = re.compile(r"^(?:dx|hx)\.doi\.org(?=/|$)")


def url_key(url: str) -> str:
    """Compare URLs without scheme, ``www.``, case, or a trailing slash."""
    text = url.strip().casefold()
    text = re.sub(r"^[a-z]+://", "", text).removeprefix("www.")
    text = _DOI_RESOLVER.sub("doi.org", text)
    return text.rstrip("/")


_SECOND_LEVEL = frozenset(
    {"ac", "co", "com", "edu", "gov", "net", "org", "or", "ne", "go"}
)
_SHARED_HOSTS = frozenset(
    {"blogspot.com", "github.io", "weebly.com", "wixsite.com", "wordpress.com"}
)
_COUNTRY_CODE_LENGTH = 2


def site_key(host: str) -> str:
    """The site a host belongs to: ``link.springer.com`` -> ``springer.com``.

    shortcut: two-letter country codes with a generic second level
    (``tandf.co.uk``) keep three labels; without a public suffix list, rarer
    suffixes (``.nom.br``) count as one site. Shared hosting keeps the host.
    """
    labels = host.split(".")
    country = len(labels[-1]) == _COUNTRY_CODE_LENGTH
    keep = 3 if country and len(labels) > 1 and labels[-2] in _SECOND_LEVEL else 2
    site = ".".join(labels[-keep:])
    return host if site in _SHARED_HOSTS else site


def compare_urls(values: list[str]) -> ConflictLevel:
    """Same host and path agree; another path or host on the same site is minor.

    ``https://link.springer.com/journal/10551`` and
    ``http://www.springer.com/journal/10551`` name one site, so they differ
    only in a minor way.
    """
    keys = {url_key(value) for value in values}
    if len(keys) == 1:
        return ConflictLevel.NONE
    sites = {site_key(key.split("/", 1)[0].split(":", 1)[0]) for key in keys}
    return ConflictLevel.MINOR if len(sites) == 1 else ConflictLevel.CONFLICT


AMOUNT_TOLERANCE = 0.01
"""Relative gap below which two sums in one currency differ only by rounding."""


def compare_amounts(values: list[Amount]) -> ConflictLevel:
    """Sums in one currency conflict unless they are within 1% of each other.

    Sums within 1% (5,838,580 and 5,838,576 EUR for one EC grant) and sums in
    different currencies are minor.
    """
    if len({(value.currency, round(value.value, 2)) for value in values}) == 1:
        return ConflictLevel.NONE
    if len({value.currency for value in values}) > 1:
        return ConflictLevel.MINOR
    sums = [value.value for value in values]
    if max(sums) - min(sums) <= AMOUNT_TOLERANCE * max(abs(s) for s in sums):
        return ConflictLevel.MINOR
    return ConflictLevel.CONFLICT


COORD_TOLERANCE = 0.05
"""Gap in degrees below which two coordinates name one place (about 5 km)."""
COORD_MINOR = 0.5
"""Gap in degrees below which two coordinates are a naming variant, not a conflict."""


def compare_coords(values: list[float]) -> ConflictLevel:
    """Coordinates within 0.05 degrees agree; within 0.5 degrees are minor.

    Sources round coordinates differently (``52.239278`` and ``52.24`` are
    one place), so exact equality would flag almost every organization.
    """
    gap = max(values) - min(values)
    if gap <= COORD_TOLERANCE:
        return ConflictLevel.NONE
    if gap <= COORD_MINOR:
        return ConflictLevel.MINOR
    return ConflictLevel.CONFLICT


def compare_orgs(values: list[OrgRef]) -> ConflictLevel:
    """Different ROR ids conflict; different names are minor.

    Names are compared whenever they can disambiguate: two values without
    ROR ids, or one ROR id beside a value that carries none. Values that
    all carry the same ROR id are one organization whatever they call it.
    """
    rors = {value.ror for value in values if value.ror}
    if len(rors) > 1:
        return ConflictLevel.CONFLICT
    named = [value.name for value in values if value.name]
    if len(named) < 2 or (rors and all(value.ror for value in values)):  # noqa: PLR2004
        return ConflictLevel.NONE
    return compare_labels(named)


def org_key(org: OrgRef) -> Hashable:
    """Two references with the same ROR id, else the same name, are one organization."""
    return ("ror", org.ror) if org.ror else ("name", text_key(org.name))


def person_key(person: PersonRef) -> Hashable:
    """Two references with the same ORCID, else the same name, are one person."""
    return ("orcid", person.orcid) if person.orcid else ("name", text_key(person.name))


def topic_key(topic: Topic) -> Hashable:
    """Two topics with the same scheme and normalized name are one topic."""
    return (topic.scheme or "", text_key(topic.name))


DEFAULT_ORDER: dict[EntityKind, tuple[str, ...]] = {
    EntityKind.WORK: (
        "crossref",
        "datacite",
        "openalex",
        "openaire",
        "europepmc",
        "europepmc_fulltext",
        "opencitations",
        "oai",
        "retraction_watch",
    ),
    EntityKind.PERSON: ("orcid", "openaire", "openalex", "wikidata"),
    EntityKind.ORGANIZATION: ("ror", "crossref", "openalex", "openaire", "wikidata"),
    EntityKind.VENUE: ("issn", "doaj", "crossref", "openalex", "wikidata", "oai"),
    EntityKind.PROJECT: (
        "nihreporter",
        "ukrigtr",
        "nsfawards",
        "crossref",
        "openaire",
        "openalex",
    ),
}
"""Source order per entity kind: the authority for the entity comes first.

Works: the DOI registration agency (Crossref or DataCite) comes first, and
repository records harvested over OAI-PMH (``oai``) come last, because their
Dublin Core is checked loosely. OpenCitations Meta comes after the other
aggregators: the lab trial found wrong venues on 4 of 33 of its records.
The JATS full text (``europepmc_fulltext``) comes after the Europe PMC search
record: it donates only byline details, references, funding, and keywords,
so it must not be the base list of authors.

Persons: the ORCID record is the person's own statement. Organizations: ROR
curates the registry, and Crossref's Funder Registry names funders. Venues:
the ISSN Portal assigns ISSNs and ISSN-L and holds the key title. Projects:
each funder's own database (NIH RePORTER, UKRI Gateway to Research, NSF Award
Search) answers only for its own grants and ranks above the aggregators.
"""

DEFAULT_FIELD_ORDER: dict[str, tuple[str, ...]] = {
    "work.author_orcid": (
        "crossref",
        "datacite",
        "europepmc_fulltext",
        "openaire",
        "europepmc",
        "openalex",
        "opencitations",
        "oai",
    ),
    "work.oa_status": (
        "openalex",
        "openaire",
        "europepmc",
        "crossref",
        "datacite",
        "oai",
    ),
    "work.locations": (
        "openalex",
        "openaire",
        "crossref",
        "datacite",
        "europepmc",
        "oai",
    ),
    "organization.name": ("crossref", "ror", "openalex", "openaire", "wikidata"),
    "venue.apc": ("doaj", "openalex"),
    "venue.licenses": ("doaj", "crossref", "openalex"),
}
"""Source order for single fields that differ from their kind's order.

``work.author_orcid``: publishers deposit Crossref and DataCite ORCIDs, and
the JATS full text carries the ORCID iDs the publisher typeset, so it comes
next. OpenAIRE ranks before OpenAlex because, in the lab trial, OpenAlex's
ORCID was never the one whose ORCID record lists the work when the two
disagreed (0 of 7), and OpenAIRE's was in 4 of 7. A claim that OpenAIRE marks
``orcid_pending`` ranks after every confirmed claim.

``work.oa_status``: OpenAlex derives its status from Unpaywall, which checks
every location; OpenAIRE's color comes next.

``work.locations``: OpenAlex classifies each location (publisher or
repository, version, license, free to read), so its values stay when two
sources name one URL; later sources add what it left empty.

``venue.apc`` and ``venue.licenses``: DOAJ collects charges and licenses
from the journal's own application.
"""

ANY_TRUE = Rule(Strategy.ANY_TRUE)
"""True when any source says true."""


SOURCE_NAMES: dict[str, str] = {
    "crossref": "Crossref",
    "datacite": "DataCite",
    "openalex": "OpenAlex",
    "openaire": "OpenAIRE",
    "europepmc": "Europe PMC",
    "europepmc_fulltext": "Europe PMC full text",
    "opencitations": "OpenCitations",
    "oai": "OAI-PMH",
    "orcid": "ORCID",
    "ror": "ROR",
    "issn": "ISSN Portal",
    "doaj": "DOAJ",
    "wikidata": "Wikidata",
    "nihreporter": "NIH RePORTER",
    "ukrigtr": "UKRI Gateway to Research",
    "nsfawards": "NSF Awards",
    "retraction_watch": "Retraction Watch",
    "jufo": "JUFO",
    "jct": "Journal Checker Tool",
    "openapc": "OpenAPC",
    "re3data": "re3data",
    "pubmed": "PubMed",
    "icite": "NIH iCite",
    "rxiv": "bioRxiv / medRxiv",
    "dblp": "DBLP",
    "zenodo": "Zenodo",
    "semanticscholar": "Semantic Scholar",
    "viaf": "VIAF",
    "lobidgnd": "lobid-GND",
    "gleif": "GLEIF",
}
"""Display names for rule sentences and reports; keys are source ids."""


def display_name(source: str) -> str:
    """The display name of ``source``; an unknown id stays as it is."""
    return SOURCE_NAMES.get(source, source)


SOURCE_LICENSES: dict[str, str | None] = {
    "orcid": "CC0-1.0",
    "wikidata": "CC0-1.0",
    "openalex": "CC0-1.0",
    "datacite": "CC0-1.0",
    "ror": "CC0-1.0",
    "opencitations": "CC0-1.0",
    "doaj": "CC0-1.0",
    "nihreporter": "LicenseRef-PublicDomain",
    "nsfawards": "LicenseRef-PublicDomain",
    "crossref": None,
    "openaire": None,
    "europepmc": None,
    "europepmc_fulltext": None,
    "issn": None,
    "oai": None,
    "ukrigtr": None,
    "retraction_watch": None,
}
"""The data license each source documents for its records, SPDX where one exists.

``None`` means the source documents no single reuse license: Crossref mixes
facts, CC0 data, and publisher copyright; repositories over OAI-PMH set their
own terms. Only :attr:`FusionPolicy.allowed_licenses` reads this table; an
empty policy lets every source donate values.
"""


@dataclass(frozen=True)
class FusionPolicy:
    """Source order per entity kind and per field, and what sources may give.

    ``fields`` keys are ``"<kind>.<field>"`` (``"work.venue"``); a few rules
    have their own key, such as ``"work.author_orcid"`` for the ORCID of a
    work's author. Fields without an entry use the kind's order in ``kinds``,
    and kinds without an entry use :data:`DEFAULT_ORDER`. Sources named in
    ``comparison_only`` are compared but never chosen, and with
    ``allowed_licenses`` set only sources that document a listed data license
    donate values (:attr:`is_canonical_source`).
    """

    kinds: dict[EntityKind, tuple[str, ...]] = field(default_factory=dict)
    fields: dict[str, tuple[str, ...]] = field(default_factory=dict)
    comparison_only: frozenset[str] = frozenset()
    """Sources shown in comparisons and discrepancy reports whose values
    fusion never picks, such as ``opencitations`` when citation data should
    be compared but not reused."""
    allowed_licenses: frozenset[str] = frozenset()
    """SPDX data licenses a source must document for fusion to take its values.

    Empty lets every source donate values. With a non-empty set, a source
    qualifies when :data:`SOURCE_LICENSES` lists one of these licenses for
    it, and a source without a documented license is barred. Barred sources
    still appear in provenance values and discrepancy reports.
    """

    def is_canonical_source(self, source: str) -> bool:
        """Whether fusion may take canonical values from ``source``.

        A ``comparison_only`` source never donates values. With
        ``allowed_licenses`` set, a source whose data license is not listed
        there, or that documents none, donates none either. Barred sources
        still show up in comparisons and discrepancies.
        """
        if source in self.comparison_only:
            return False
        if not self.allowed_licenses:
            return True
        return SOURCE_LICENSES.get(source) in self.allowed_licenses

    def order(self, kind: EntityKind, name: str) -> tuple[str, ...]:
        """Return the source order for field ``name`` of ``kind``."""
        key = f"{kind}.{name}"
        if key in self.fields:
            return self.fields[key]
        if key in DEFAULT_FIELD_ORDER:
            return DEFAULT_FIELD_ORDER[key]
        return self.kinds.get(kind, DEFAULT_ORDER.get(kind, ()))

    def rank(self, kind: EntityKind, name: str, source: str) -> int:
        """Return the position of ``source``; unknown sources rank last."""
        order = self.order(kind, name)
        return order.index(source) if source in order else len(order)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> FusionPolicy:
        """Build a policy from the JSON :meth:`to_json` returns.

        Missing keys fall back to the defaults: empty ``kinds`` and ``fields``
        maps, and no comparison-only or license-restricted sources.
        """
        return cls(
            kinds={
                EntityKind(kind): tuple(sources)
                for kind, sources in data.get("kinds", {}).items()
            },
            fields={
                key: tuple(sources) for key, sources in data.get("fields", {}).items()
            },
            comparison_only=frozenset(data.get("comparison_only", ())),
            allowed_licenses=frozenset(data.get("allowed_licenses", ())),
        )

    def to_json(self) -> dict[str, Any]:
        """Return the policy as JSON, with every source order a list."""
        return {
            "kinds": {str(kind): list(sources) for kind, sources in self.kinds.items()},
            "fields": {key: list(sources) for key, sources in self.fields.items()},
            "comparison_only": sorted(self.comparison_only),
            "allowed_licenses": sorted(self.allowed_licenses),
        }


__all__ = [
    "ANY_TRUE",
    "COORD_MINOR",
    "COORD_TOLERANCE",
    "DEFAULT_FIELD_ORDER",
    "DEFAULT_ORDER",
    "SOURCE_LICENSES",
    "SOURCE_NAMES",
    "Comparator",
    "FusionPolicy",
    "Fuser",
    "Rule",
    "authority",
    "compare_coords",
    "compare_dates",
    "compare_equal",
    "compare_labels",
    "compare_never",
    "compare_orgs",
    "compare_text",
    "custom",
    "display_name",
    "follows",
    "org_key",
    "person_key",
    "texts_agree",
    "topic_key",
    "union",
]
