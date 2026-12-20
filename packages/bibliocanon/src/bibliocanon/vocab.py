"""Shared vocabularies: licenses, languages, award codes, and text comparison keys.

Each adapter maps its own source's type labels; the tables here are the ones
that several sources share.
"""

from __future__ import annotations

import html
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit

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
    "aar": "aa",
    "abk": "ab",
    "afr": "af",
    "aka": "ak",
    "alb": "sq",
    "amh": "am",
    "ara": "ar",
    "arg": "an",
    "arm": "hy",
    "asm": "as",
    "ava": "av",
    "ave": "ae",
    "aym": "ay",
    "aze": "az",
    "bak": "ba",
    "bam": "bm",
    "baq": "eu",
    "bel": "be",
    "ben": "bn",
    "bis": "bi",
    "bod": "bo",
    "bos": "bs",
    "bre": "br",
    "bul": "bg",
    "bur": "my",
    "cat": "ca",
    "ces": "cs",
    "cha": "ch",
    "che": "ce",
    "chi": "zh",
    "chu": "cu",
    "chv": "cv",
    "cor": "kw",
    "cos": "co",
    "cre": "cr",
    "cym": "cy",
    "cze": "cs",
    "dan": "da",
    "deu": "de",
    "div": "dv",
    "dut": "nl",
    "dut/nld": "nl",
    "dzo": "dz",
    "ell": "el",
    "eng": "en",
    "epo": "eo",
    "est": "et",
    "eus": "eu",
    "ewe": "ee",
    "fao": "fo",
    "fas": "fa",
    "fij": "fj",
    "fin": "fi",
    "fra": "fr",
    "fre": "fr",
    "fry": "fy",
    "ful": "ff",
    "geo": "ka",
    "ger": "de",
    "gla": "gd",
    "gle": "ga",
    "glg": "gl",
    "glv": "gv",
    "gre": "el",
    "grn": "gn",
    "guj": "gu",
    "hat": "ht",
    "hau": "ha",
    "heb": "he",
    "her": "hz",
    "hin": "hi",
    "hmo": "ho",
    "hrv": "hr",
    "hun": "hu",
    "hye": "hy",
    "ibo": "ig",
    "ice": "is",
    "ido": "io",
    "iii": "ii",
    "iku": "iu",
    "ile": "ie",
    "ina": "ia",
    "ind": "id",
    "ipk": "ik",
    "isl": "is",
    "ita": "it",
    "jav": "jv",
    "jpn": "ja",
    "kal": "kl",
    "kan": "kn",
    "kas": "ks",
    "kat": "ka",
    "kau": "kr",
    "kaz": "kk",
    "khm": "km",
    "kik": "ki",
    "kin": "rw",
    "kir": "ky",
    "kom": "kv",
    "kon": "kg",
    "kor": "ko",
    "kua": "kj",
    "kur": "ku",
    "lao": "lo",
    "lat": "la",
    "lav": "lv",
    "lim": "li",
    "lin": "ln",
    "lit": "lt",
    "ltz": "lb",
    "lub": "lu",
    "lug": "lg",
    "mac": "mk",
    "mah": "mh",
    "mal": "ml",
    "mao": "mi",
    "mar": "mr",
    "may": "ms",
    "mkd": "mk",
    "mlg": "mg",
    "mlt": "mt",
    "mon": "mn",
    "mri": "mi",
    "msa": "ms",
    "mya": "my",
    "nau": "na",
    "nav": "nv",
    "nbl": "nr",
    "nde": "nd",
    "ndo": "ng",
    "nep": "ne",
    "nld": "nl",
    "nno": "nn",
    "nob": "nb",
    "nor": "no",
    "nya": "ny",
    "oci": "oc",
    "oji": "oj",
    "ori": "or",
    "orm": "om",
    "oss": "os",
    "pan": "pa",
    "per": "fa",
    "pli": "pi",
    "pol": "pl",
    "por": "pt",
    "pus": "ps",
    "que": "qu",
    "roh": "rm",
    "ron": "ro",
    "rum": "ro",
    "run": "rn",
    "rus": "ru",
    "sag": "sg",
    "san": "sa",
    "sin": "si",
    "slk": "sk",
    "slo": "sk",
    "slv": "sl",
    "sme": "se",
    "smo": "sm",
    "sna": "sn",
    "snd": "sd",
    "som": "so",
    "sot": "st",
    "spa": "es",
    "srd": "sc",
    "srp": "sr",
    "ssw": "ss",
    "sun": "su",
    "swa": "sw",
    "swe": "sv",
    "tah": "ty",
    "tam": "ta",
    "tat": "tt",
    "tel": "te",
    "tgk": "tg",
    "tgl": "tl",
    "tha": "th",
    "tib": "bo",
    "tir": "ti",
    "ton": "to",
    "tsn": "tn",
    "tso": "ts",
    "tuk": "tk",
    "tur": "tr",
    "twi": "tw",
    "uig": "ug",
    "ukr": "uk",
    "urd": "ur",
    "uzb": "uz",
    "ven": "ve",
    "vie": "vi",
    "vol": "vo",
    "wel": "cy",
    "wln": "wa",
    "wol": "wo",
    "xho": "xh",
    "yid": "yi",
    "yor": "yo",
    "zha": "za",
    "zho": "zh",
    "zul": "zu",
}
_UNDETERMINED = frozenset({"und", "unknown", "mul", "zxx"})


def language_of(raw: str | None) -> str | None:
    """Map an ISO 639-1, ISO 639-2, or BCP-47 code to ISO 639-1; ``None`` when unknown."""
    if raw is None:
        return None
    code = raw.strip().lower().split("-", 1)[0]
    if not code or code in _UNDETERMINED:
        return None
    if len(code) == 2 and code.isascii() and code.isalpha():  # noqa: PLR2004
        return code
    return _LANGUAGES.get(code)


# English country names (CLDR short names plus the ISO 3166 forms that
# registries such as JUFO print) to ISO 3166-1 alpha-2, keyed casefolded.
_COUNTRIES = {
    "afghanistan": "AF",
    "albania": "AL",
    "algeria": "DZ",
    "american samoa": "AS",
    "andorra": "AD",
    "angola": "AO",
    "anguilla": "AI",
    "antarctica": "AQ",
    "antigua & barbuda": "AG",
    "argentina": "AR",
    "armenia": "AM",
    "aruba": "AW",
    "ascension island": "AC",
    "australia": "AU",
    "austria": "AT",
    "azerbaijan": "AZ",
    "bahamas": "BS",
    "bahrain": "BH",
    "bangladesh": "BD",
    "barbados": "BB",
    "belarus": "BY",
    "belgium": "BE",
    "belize": "BZ",
    "benin": "BJ",
    "bermuda": "BM",
    "bhutan": "BT",
    "bolivia": "BO",
    "bolivia, plurinational state of": "BO",
    "bosnia & herzegovina": "BA",
    "bosnia and herzegovina": "BA",
    "botswana": "BW",
    "bouvet island": "BV",
    "brazil": "BR",
    "british indian ocean territory": "IO",
    "british virgin islands": "VG",
    "brunei": "BN",
    "brunei darussalam": "BN",
    "bulgaria": "BG",
    "burkina faso": "BF",
    "burundi": "BI",
    "cambodia": "KH",
    "cameroon": "CM",
    "canada": "CA",
    "canary islands": "IC",
    "cape verde": "CV",
    "caribbean netherlands": "BQ",
    "cayman islands": "KY",
    "central african republic": "CF",
    "ceuta & melilla": "EA",
    "chad": "TD",
    "chile": "CL",
    "china": "CN",
    "christmas island": "CX",
    "clipperton island": "CP",
    "cocos (keeling) islands": "CC",
    "colombia": "CO",
    "comoros": "KM",
    "congo - brazzaville": "CG",
    "congo - kinshasa": "CD",
    "congo, the democratic republic of the": "CD",
    "cook islands": "CK",
    "costa rica": "CR",
    "croatia": "HR",
    "cuba": "CU",
    "curaçao": "CW",
    "cyprus": "CY",
    "czech republic": "CZ",
    "czechia": "CZ",
    "côte d’ivoire": "CI",
    "denmark": "DK",
    "diego garcia": "DG",
    "djibouti": "DJ",
    "dominica": "DM",
    "dominican republic": "DO",
    "ecuador": "EC",
    "egypt": "EG",
    "el salvador": "SV",
    "equatorial guinea": "GQ",
    "eritrea": "ER",
    "estonia": "EE",
    "eswatini": "SZ",
    "ethiopia": "ET",
    "falkland islands": "FK",
    "faroe islands": "FO",
    "fiji": "FJ",
    "finland": "FI",
    "france": "FR",
    "french guiana": "GF",
    "french polynesia": "PF",
    "french southern and antarctic lands": "TF",
    "gabon": "GA",
    "gambia": "GM",
    "georgia": "GE",
    "germany": "DE",
    "ghana": "GH",
    "gibraltar": "GI",
    "greece": "GR",
    "greenland": "GL",
    "grenada": "GD",
    "guadeloupe": "GP",
    "guam": "GU",
    "guatemala": "GT",
    "guernsey": "GG",
    "guinea": "GN",
    "guinea-bissau": "GW",
    "guyana": "GY",
    "haiti": "HT",
    "heard island & mcdonald islands": "HM",
    "honduras": "HN",
    "hong kong": "HK",
    "hong kong sar china": "HK",
    "hungary": "HU",
    "iceland": "IS",
    "india": "IN",
    "indonesia": "ID",
    "iran": "IR",
    "iran, islamic republic of": "IR",
    "iraq": "IQ",
    "ireland": "IE",
    "isle of man": "IM",
    "israel": "IL",
    "italy": "IT",
    "jamaica": "JM",
    "japan": "JP",
    "jersey": "JE",
    "jordan": "JO",
    "kazakhstan": "KZ",
    "kenya": "KE",
    "kiribati": "KI",
    "korea, democratic people's republic of": "KP",
    "korea, republic of": "KR",
    "kosovo": "XK",
    "kuwait": "KW",
    "kyrgyzstan": "KG",
    "lao people's democratic republic": "LA",
    "laos": "LA",
    "latvia": "LV",
    "lebanon": "LB",
    "lesotho": "LS",
    "liberia": "LR",
    "libya": "LY",
    "liechtenstein": "LI",
    "lithuania": "LT",
    "luxembourg": "LU",
    "macao sar china": "MO",
    "macedonia": "MK",
    "madagascar": "MG",
    "malawi": "MW",
    "malaysia": "MY",
    "maldives": "MV",
    "mali": "ML",
    "malta": "MT",
    "marshall islands": "MH",
    "martinique": "MQ",
    "mauritania": "MR",
    "mauritius": "MU",
    "mayotte": "YT",
    "mexico": "MX",
    "micronesia": "FM",
    "moldova": "MD",
    "moldova, republic of": "MD",
    "monaco": "MC",
    "mongolia": "MN",
    "montenegro": "ME",
    "montserrat": "MS",
    "morocco": "MA",
    "mozambique": "MZ",
    "myanmar (burma)": "MM",
    "namibia": "NA",
    "nauru": "NR",
    "nepal": "NP",
    "netherlands": "NL",
    "new caledonia": "NC",
    "new zealand": "NZ",
    "nicaragua": "NI",
    "niger": "NE",
    "nigeria": "NG",
    "niue": "NU",
    "norfolk island": "NF",
    "north korea": "KP",
    "north macedonia": "MK",
    "northern mariana islands": "MP",
    "norway": "NO",
    "oman": "OM",
    "pakistan": "PK",
    "palau": "PW",
    "palestine, state of": "PS",
    "palestinian territories": "PS",
    "panama": "PA",
    "papua new guinea": "PG",
    "paraguay": "PY",
    "peru": "PE",
    "philippines": "PH",
    "pitcairn islands": "PN",
    "poland": "PL",
    "portugal": "PT",
    "puerto rico": "PR",
    "qatar": "QA",
    "republic of china": "TW",
    "romania": "RO",
    "russia": "RU",
    "russian federation": "RU",
    "rwanda": "RW",
    "réunion": "RE",
    "samoa": "WS",
    "san marino": "SM",
    "sark": "CQ",
    "saudi arabia": "SA",
    "senegal": "SN",
    "serbia": "RS",
    "seychelles": "SC",
    "sierra leone": "SL",
    "singapore": "SG",
    "sint maarten": "SX",
    "slovakia": "SK",
    "slovenia": "SI",
    "solomon islands": "SB",
    "somalia": "SO",
    "south africa": "ZA",
    "south georgia & south sandwich islands": "GS",
    "south korea": "KR",
    "south sudan": "SS",
    "spain": "ES",
    "sri lanka": "LK",
    "st. barthélemy": "BL",
    "st. helena, ascension & tristan da cunha": "SH",
    "st. kitts & nevis": "KN",
    "st. lucia": "LC",
    "st. martin": "MF",
    "st. pierre & miquelon": "PM",
    "st. vincent & grenadines": "VC",
    "sudan": "SD",
    "suriname": "SR",
    "svalbard & jan mayen": "SJ",
    "sweden": "SE",
    "switzerland": "CH",
    "syria": "SY",
    "syrian arab republic": "SY",
    "são tomé & príncipe": "ST",
    "taiwan": "TW",
    "taiwan, province of china": "TW",
    "tajikistan": "TJ",
    "tanzania": "TZ",
    "tanzania, united republic of": "TZ",
    "thailand": "TH",
    "timor-leste": "TL",
    "togo": "TG",
    "tokelau": "TK",
    "tonga": "TO",
    "trinidad & tobago": "TT",
    "tristan da cunha": "TA",
    "tunisia": "TN",
    "turkey": "TR",
    "turkmenistan": "TM",
    "turks & caicos islands": "TC",
    "tuvalu": "TV",
    "türkiye": "TR",
    "u.s. outlying islands": "UM",
    "u.s. virgin islands": "VI",
    "uganda": "UG",
    "ukraine": "UA",
    "united arab emirates": "AE",
    "united kingdom": "GB",
    "united states": "US",
    "uruguay": "UY",
    "uzbekistan": "UZ",
    "vanuatu": "VU",
    "vatican city": "VA",
    "venezuela": "VE",
    "venezuela, bolivarian republic of": "VE",
    "viet nam": "VN",
    "vietnam": "VN",
    "virgin islands, british": "VG",
    "virgin islands, u.s.": "VI",
    "wallis & futuna": "WF",
    "western sahara": "EH",
    "yemen": "YE",
    "zambia": "ZM",
    "zimbabwe": "ZW",
    "åland islands": "AX",
}


def _country_key(name: str) -> str:
    """The lookup key of a country name: CLDR writes "&" and "’" where the
    ISO 3166 names that DOAJ prints write "and" and "'"."""
    return name.casefold().replace(" & ", " and ").replace("’", "'")


_COUNTRY_KEYS = {_country_key(name): code for name, code in _COUNTRIES.items()}

COUNTRY_CODES = frozenset(_COUNTRIES.values())
"""ISO 3166-1 alpha-2 codes, plus the reserved codes ``XK`` (Kosovo) and
``AC``, ``CP``, ``CQ``, ``DG``, ``EA``, ``IC``, ``TA``."""


def country_of(raw: str | None) -> str | None:
    """Map an ISO 3166-1 alpha-2 code or an English country name to the
    alpha-2 code; ``None`` when unknown (``INTERNATIONAL`` and ``II``
    included)."""
    text = clean_text(raw)
    if text is None:
        return None
    if len(text) == 2 and text.isascii() and text.isalpha():  # noqa: PLR2004
        code = text.upper()
        return code if code in COUNTRY_CODES else None
    return _COUNTRY_KEYS.get(_country_key(text))


def country_code_problem(value: Any) -> str | None:
    """Why ``value`` is not a country code, or ``None`` when it is one."""
    if str(value).upper() in COUNTRY_CODES:
        return None
    return f"{value} is not an ISO 3166-1 country code."


_CATALOGUE_HOSTS = {
    "firstsearch.oclc.org": "an OCLC FirstSearch catalogue link",
    "worldcat.org": "a WorldCat catalogue link",
    "search.ebscohost.com": "an EBSCO database link",
}


def homepage_problem(value: Any) -> str | None:
    """Why ``value`` is not a journal's own website, or ``None`` when it
    may be one. Catalogue, database, and link-resolver addresses describe
    access through a library, not the journal."""
    parts = urlsplit(str(value).strip())
    host = (parts.hostname or "").removeprefix("www.")
    if host.startswith("books.google.") or (
        host.startswith("google.") and parts.path.startswith("/books")
    ):
        found = "a Google Books page"
    elif host in _CATALOGUE_HOSTS:
        found = _CATALOGUE_HOSTS[host]
    elif "openurl" in f"{parts.path}?{parts.query}".casefold() or host.startswith(
        "sfx."
    ):
        found = "a library link resolver address"
    else:
        return None
    return f"The address is {found}, not the journal's website."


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
        members = [item for item in licenses if item.family == family]
        return next((item for item in members if item.spdx is not None), members[0])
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
