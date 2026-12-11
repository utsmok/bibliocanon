"""Shared vocabularies: licenses, languages, award codes, and text comparison keys.

Each adapter maps its own source's type labels; the tables here are the ones
that several sources share.
"""

from __future__ import annotations

import html
import re
import unicodedata

from .model import License

_CC_URL = re.compile(
    r"creativecommons\.org/(?:licenses/(?P<terms>[a-z-]+)|publicdomain/(?P<pd>zero|mark))"
    r"(?:/(?P<version>\d\.\d))?",
    re.IGNORECASE,
)
_CC_TEXT = re.compile(
    r"^cc[\s_-]*(?P<terms>(?:by|nc|nd|sa|0|zero)(?:[\s_-]+(?:by|nc|nd|sa))*)"
    r"(?:[\s_-]+(?P<version>\d\.\d))?$",
    re.IGNORECASE,
)
_SPDX_FAMILIES = {
    "cc0-1.0": ("CC0-1.0", "cc0"),
    "mit": ("MIT", "mit"),
    "apache-2.0": ("Apache-2.0", "apache"),
    "gpl-3.0": ("GPL-3.0-only", "gpl"),
    "lgpl-2.1": ("LGPL-2.1-only", "lgpl"),
}
_TEXT_FAMILIES = {
    "public-domain": "public-domain",
    "lgpl": "lgpl",
    "gpl": "gpl",
    "mit": "mit",
}
_URL_FAMILIES = {
    "gnu.org/licenses/lgpl-2.1": ("LGPL-2.1-only", "lgpl"),
    "gnu.org/licenses/gpl-3.0": ("GPL-3.0-only", "gpl"),
    "opensource.org/licenses/mit": ("MIT", "mit"),
}
_NO_LICENSE = frozenset({"unspecified", "unknown", "other", "none", "n/a"})


def _cc(terms: str, version: str | None) -> License | None:
    parts = [p for p in re.split(r"[\s_-]+", terms.lower()) if p]
    if parts in (["0"], ["zero"]):
        return License(raw="", spdx="CC0-1.0", family="cc0")
    if not parts or parts[0] != "by":
        return None
    family = "cc-" + "-".join(parts)
    spdx = f"CC-{'-'.join(p.upper() for p in parts)}-{version}" if version else None
    return License(raw="", spdx=spdx, family=family)


def license_of(raw: str | None) -> License | None:
    """Map a source's license value to a :class:`License`; ``None`` for "no license".

    Recognizes Creative Commons URLs (``https://creativecommons.org/licenses/by/4.0/``),
    labels (``CC BY NC``, ``cc-by``, ``cc-by-4.0``), SPDX ids, and a few
    software license URLs. Anything else, such as a publisher
    text-and-data-mining license URL, stays raw with no family.
    """
    if raw is None or not raw.strip():
        return None
    text = raw.strip()
    lowered = text.lower()
    if lowered in _NO_LICENSE:
        return None
    mapped: License | None = None
    if url_match := _CC_URL.search(text):
        if url_match["pd"] == "zero":
            mapped = License(raw="", spdx="CC0-1.0", family="cc0")
        elif url_match["pd"] == "mark":
            mapped = License(raw="", family="public-domain")
        else:
            mapped = _cc(url_match["terms"], url_match["version"])
    elif text_match := _CC_TEXT.match(lowered):
        mapped = _cc(text_match["terms"], text_match["version"])
    elif lowered in _SPDX_FAMILIES:
        spdx, family = _SPDX_FAMILIES[lowered]
        mapped = License(raw="", spdx=spdx, family=family)
    elif lowered in _TEXT_FAMILIES:
        mapped = License(raw="", family=_TEXT_FAMILIES[lowered])
    else:
        for fragment, (spdx, family) in _URL_FAMILIES.items():
            if fragment in lowered:
                mapped = License(raw="", spdx=spdx, family=family)
                break
    if mapped is None:
        return License(raw=text)
    return mapped.model_copy(update={"raw": text})


_LANGUAGES = {
    "eng": "en",
    "nld": "nl",
    "dut": "nl",
    "dut/nld": "nl",
    "deu": "de",
    "ger": "de",
    "fra": "fr",
    "fre": "fr",
    "spa": "es",
    "ita": "it",
    "por": "pt",
    "zho": "zh",
    "chi": "zh",
    "jpn": "ja",
    "rus": "ru",
}
_UNDETERMINED = frozenset({"und", "unknown", "mul", "zxx"})


def language_of(raw: str | None) -> str | None:
    """Map an ISO 639-1 or 639-2 code to ISO 639-1; ``None`` when undetermined or unknown."""
    if raw is None:
        return None
    code = raw.strip().lower()
    if not code or code in _UNDETERMINED:
        return None
    if len(code) == 2 and code.isalpha():  # noqa: PLR2004
        return code
    return _LANGUAGES.get(code)


NOT_AN_AWARD = frozenset(
    {
        "unidentified",
        "horizon2020",
        "h2020",
        "fp7",
        "none",
        "na",
        "n/a",
        "unknown",
    }
)
"""Award values that sources fill in but that name a programme or nothing."""


def award_key(raw: str | None) -> str | None:
    """Return the comparison key of an award code; ``None`` when it is not an award.

    The key drops whitespace and case, so ``CRG /2022/006973`` and
    ``CRG/2022/006973`` compare equal.
    """
    if raw is None:
        return None
    key = re.sub(r"\s+", "", raw).casefold()
    if not key or key in NOT_AN_AWARD:
        return None
    return key


_MARKUP = re.compile(r"<[^>]+>")
_BLOCK_TAG = re.compile(
    r"</?(?:jats:)?(?:p|sec|title|list-item|br)\b[^>]*>", re.IGNORECASE
)
_ABSTRACT_HEADING = re.compile(
    r"<(?:jats:)?title>\s*abstract\s*</(?:jats:)?title>", re.IGNORECASE
)


def clean_text(raw: str | None) -> str | None:
    """Strip markup and HTML entities and collapse whitespace; ``None`` when empty.

    Block tags (``<jats:p>``, ``<jats:title>``) become spaces so paragraphs do
    not run together, and a ``<jats:title>Abstract</jats:title>`` heading,
    which Crossref abstracts often carry, is dropped.
    """
    if raw is None:
        return None
    text = html.unescape(raw)
    text = _ABSTRACT_HEADING.sub("", text)
    text = _BLOCK_TAG.sub(" ", text)
    text = _MARKUP.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def text_key(raw: str | None) -> str:
    """Return a key for comparing titles and names across sources.

    The key is casefolded, without markup, accents, punctuation, or a leading
    "The ".
    """
    text = clean_text(raw) or ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text.removeprefix("the ")


_PARTICLES = frozenset(
    [
        "de",
        "van",
        "von",
        "der",
        "den",
        "la",
        "le",
        "del",
        "di",
        "da",
        "dos",
        "ter",
        "el",
        "al",
        "bin",
        "abu",
        "ten",
        "ben",
    ]
)


def location_license(licenses: list[License] | None) -> License | None:
    """The one license of a record, for its locations: several rights
    statements often restate the same family (a name and a URL), so one
    distinct family counts as one license."""
    if not licenses:
        return None
    families = {license.family for license in licenses if license.family is not None}
    if len(families) == 1:
        family = next(iter(families))
        return next(item for item in licenses if item.family == family)
    if len(families) == 0 and len(licenses) == 1:
        return licenses[0]
    return None


def split_name(full: str) -> tuple[str | None, str | None]:
    """Split a display name into ``(given, family)``.

    "Family, Given" (OpenAIRE, DataCite) splits at the comma; "Given Family"
    (OpenAlex) splits before the last word, and a trailing particle stays
    with the family ("de By", "van der Berg" -> family "van der Berg").
    """
    name = full.strip()
    if "," in name:
        family, _, given = name.partition(",")
        return given.strip() or None, family.strip() or None
    given, _, family = name.rpartition(" ")
    if not given or not family:
        return given or None, family or None
    # Every trailing particle belongs with the family name, so "Jan van der
    # Berg" splits into ("Jan", "van der Berg") and not ("Jan van", ...).
    while True:
        head, _, particle = given.rpartition(" ")
        if not head or particle.casefold() not in _PARTICLES:
            break
        given, family = head, f"{particle} {family}"
    return given, family


__all__ = [
    "NOT_AN_AWARD",
    "award_key",
    "clean_text",
    "language_of",
    "license_of",
    "location_license",
    "split_name",
    "text_key",
]
