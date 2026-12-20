"""Configurable person-name normalization and work-anchored matching.

Fixes the seven matching faults that surfaced in downstream
author-identity work:

1. **Romanized Family-Given order**: matches ``"Zhang Wei"`` and
   ``"Kim Min-Jae"`` against explicit ``(given, family)`` fields using a
   dedicated ``name-reversed`` rung.
2. **Unicode-preserving normalization**: strips diacritics from Latin, Greek,
   and Cyrillic characters while keeping Han, Hangul (NFC-composed), Kana
   (voicing preserved), Arabic, Hebrew, Devanagari, Thai, and other scripts
   intact instead of collapsing them to empty strings.
3. **Vietnamese ``Đ``/``đ`` handling**: transliterates ``Đ``/``đ`` (and other
   non-decomposing Latin letters such as ``ø``, ``ł``, ``ß``, ``æ``, ``œ``)
   before comparison so ``"Nguyễn Văn Đạt"`` matches ``"Nguyen Van Dat"``.
4. **Hyphenated versus joined given names**: matches ``"Wei-Ming"`` against
   ``"Weiming"`` and ``"Wei Ming"`` via a configurable ``name-joined-given``
   rung.
5. **Expanded East and Southeast Asian surname guard**: includes curated
   Chinese (Mandarin, Cantonese, Wade-Giles, Hokkien), Korean, Vietnamese, and
   CJK/Hangul script surnames (removing the ``"zhuy"`` typo), and checks the
   given block as a surname only when explicitly requested or evaluating a
   reversed name order.
6. **Length-aware fuzzy thresholds**: scales the Levenshtein InDel ratio floor
   by surname length (2 to 5+ characters) while requiring matching first
   initials so single-initial substitutions never pass.
7. **Mononyms and patronymic connectors**: handles mononyms without matching
   them against full-named persons, and normalizes Malay, Indonesian, Arabic,
   and Tamil patronymic connectors (``binti``, ``binte``, ``bt``, ``bin``,
   ``ibn``, ``ibnu``, ``anak``, ``a/l``, ``a/p``, ``s/o``, ``d/o``, ``w/o``)
   with gender-conflict protection.

Applications configure which rungs run, which rungs auto-accept versus queue
for review, and how strict the surname guard and fuzzy thresholds are through
:class:`PersonMatchPolicy`.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass, field
from typing import Any, Literal

METHOD_ORCID = "orcid-exact"
METHOD_NAME_EXACT = "name-exact"
METHOD_NAME_REVERSED = "name-reversed"
METHOD_GIVEN_JOINED = "name-joined-given"
METHOD_INITIALS = "name-initials"
METHOD_MONONYM = "mononym-exact"
METHOD_FAMILY_UNIQUE = "family-unique"
METHOD_FUZZY = "name-fuzzy-strict"

DEFAULT_RUNGS: tuple[str, ...] = (
    METHOD_ORCID,
    METHOD_NAME_EXACT,
    METHOD_NAME_REVERSED,
    METHOD_GIVEN_JOINED,
    METHOD_INITIALS,
    METHOD_MONONYM,
    METHOD_FAMILY_UNIQUE,
    METHOD_FUZZY,
)

DEFAULT_AUTO_ACCEPT_RUNGS: frozenset[str] = frozenset(
    {
        METHOD_ORCID,
        METHOD_NAME_EXACT,
        METHOD_GIVEN_JOINED,
    }
)

DEFAULT_EVIDENCE_AUTO_ACCEPT_RUNGS: frozenset[str] = frozenset(
    {
        METHOD_NAME_REVERSED,
        METHOD_INITIALS,
    }
)

DEFAULT_CONFIDENCE: dict[str, float] = {
    METHOD_ORCID: 1.0,
    METHOD_NAME_EXACT: 0.95,
    METHOD_NAME_REVERSED: 0.90,
    METHOD_GIVEN_JOINED: 0.88,
    METHOD_INITIALS: 0.80,
    METHOD_MONONYM: 0.72,
    METHOD_FAMILY_UNIQUE: 0.70,
    METHOD_FUZZY: 0.60,
}

DEFAULT_METHOD_RANK: dict[str, int] = {
    METHOD_FUZZY: 1,
    METHOD_FAMILY_UNIQUE: 2,
    METHOD_MONONYM: 3,
    METHOD_INITIALS: 4,
    METHOD_GIVEN_JOINED: 5,
    METHOD_NAME_REVERSED: 6,
    METHOD_NAME_EXACT: 7,
    METHOD_ORCID: 8,
}

#: Max surname length -> minimum Levenshtein InDel ratio on tight
#: initials+family form. Surnames longer than the last entry use
#: :attr:`PersonMatchPolicy.fuzzy_default_threshold`.
DEFAULT_FUZZY_THRESHOLDS: tuple[tuple[int, float], ...] = (
    (2, 0.85),
    (3, 0.88),
    (4, 0.90),
    (5, 0.91),
)
DEFAULT_FUZZY_THRESHOLD = 0.92

# ── Surname tables (East and Southeast Asia) ────────────────────────────────

CHINESE_SURNAMES: frozenset[str] = frozenset(
    {
        # Common Mandarin pinyin (plus frequent Wade-Giles / Cantonese / Hokkien)
        "ai",
        "an",
        "au",
        "bai",
        "bao",
        "bi",
        "bian",
        "bo",
        "bu",
        "cai",
        "cao",
        "chan",
        "chang",
        "chao",
        "che",
        "chen",
        "cheng",
        "cheung",
        "chi",
        "chiang",
        "chong",
        "chou",
        "chow",
        "chu",
        "chua",
        "chui",
        "chung",
        "cong",
        "cui",
        "dai",
        "deng",
        "ding",
        "dong",
        "du",
        "duan",
        "fan",
        "fang",
        "fei",
        "feng",
        "fong",
        "fu",
        "fung",
        "gan",
        "gao",
        "ge",
        "geng",
        "goh",
        "gong",
        "gu",
        "guan",
        "guo",
        "han",
        "hao",
        "he",
        "ho",
        "hong",
        "hou",
        "hsiao",
        "hsieh",
        "hsu",
        "hu",
        "hua",
        "huang",
        "hui",
        "hung",
        "hwang",
        "ip",
        "ji",
        "jia",
        "jian",
        "jiang",
        "jiao",
        "jie",
        "jin",
        "jing",
        "ju",
        "kang",
        "ke",
        "kong",
        "ku",
        "kuo",
        "kwok",
        "kwong",
        "lai",
        "lam",
        "lan",
        "lang",
        "lau",
        "law",
        "lei",
        "leung",
        "li",
        "lian",
        "liang",
        "liao",
        "lim",
        "lin",
        "ling",
        "liu",
        "lo",
        "lok",
        "long",
        "lou",
        "lu",
        "luan",
        "luk",
        "luo",
        "lv",
        "ma",
        "mai",
        "mak",
        "mao",
        "mei",
        "meng",
        "miao",
        "min",
        "mo",
        "mok",
        "mu",
        "ng",
        "ni",
        "nie",
        "ning",
        "niu",
        "ong",
        "ou",
        "ouyang",
        "pan",
        "pang",
        "pei",
        "peng",
        "pi",
        "ping",
        "poon",
        "qi",
        "qian",
        "qiang",
        "qiao",
        "qin",
        "qiu",
        "qu",
        "quan",
        "rao",
        "ren",
        "rong",
        "ruan",
        "shan",
        "shao",
        "shen",
        "sheng",
        "shi",
        "shu",
        "shum",
        "si",
        "sima",
        "siu",
        "so",
        "song",
        "su",
        "sun",
        "szeto",
        "tam",
        "tan",
        "tang",
        "tao",
        "teng",
        "tian",
        "ting",
        "tong",
        "tsai",
        "tsang",
        "tse",
        "tso",
        "tsui",
        "tu",
        "wan",
        "wang",
        "wei",
        "wen",
        "wong",
        "wu",
        "xi",
        "xia",
        "xiang",
        "xiao",
        "xie",
        "xin",
        "xing",
        "xiong",
        "xu",
        "xue",
        "yan",
        "yang",
        "yao",
        "yap",
        "ye",
        "yeoh",
        "yeung",
        "yi",
        "yin",
        "ying",
        "yip",
        "yong",
        "you",
        "yu",
        "yuan",
        "yue",
        "yuen",
        "zeng",
        "zhai",
        "zhan",
        "zhang",
        "zhao",
        "zheng",
        "zhong",
        "zhou",
        "zhu",
        "zhuang",
        "zhuge",
        "zhuo",
        "zou",
        "zuo",
    }
)

KOREAN_SURNAMES: frozenset[str] = frozenset(
    {
        "ahn",
        "an",
        "bae",
        "baek",
        "ban",
        "bang",
        "byeon",
        "byun",
        "cha",
        "chae",
        "chang",
        "cheon",
        "cheong",
        "cho",
        "choe",
        "choi",
        "chon",
        "chu",
        "chun",
        "chung",
        "doh",
        "eom",
        "gang",
        "go",
        "gong",
        "gu",
        "gwak",
        "gwon",
        "ha",
        "ham",
        "han",
        "heo",
        "hong",
        "huh",
        "hur",
        "hwang",
        "hwangbo",
        "hyeon",
        "hyun",
        "im",
        "jang",
        "jeon",
        "jeong",
        "ji",
        "jin",
        "jo",
        "joo",
        "ju",
        "jun",
        "jung",
        "kang",
        "kim",
        "ko",
        "koh",
        "kong",
        "koo",
        "kwak",
        "kwan",
        "kwon",
        "lee",
        "lim",
        "lyu",
        "min",
        "moon",
        "mun",
        "myung",
        "na",
        "nam",
        "namgoong",
        "no",
        "noh",
        "oh",
        "ok",
        "paek",
        "paik",
        "pak",
        "park",
        "pyo",
        "pyun",
        "ra",
        "rah",
        "rhee",
        "roh",
        "ryoo",
        "ryu",
        "seo",
        "seong",
        "shim",
        "shin",
        "sim",
        "sin",
        "son",
        "song",
        "suh",
        "sung",
        "sunwoo",
        "um",
        "won",
        "woo",
        "yang",
        "yeo",
        "yeom",
        "yi",
        "yoo",
        "yoon",
        "you",
        "youn",
        "yu",
        "yun",
    }
)

VIETNAMESE_SURNAMES: frozenset[str] = frozenset(
    {
        "bui",
        "cao",
        "chau",
        "chu",
        "dang",
        "dao",
        "diep",
        "dinh",
        "do",
        "doan",
        "dong",
        "du",
        "duong",
        "giang",
        "ha",
        "ho",
        "hoang",
        "hua",
        "huynh",
        "khong",
        "kieu",
        "lai",
        "lam",
        "le",
        "luong",
        "luu",
        "ly",
        "mac",
        "mai",
        "nghiem",
        "ngo",
        "nguyen",
        "ninh",
        "nong",
        "pham",
        "phan",
        "phung",
        "quach",
        "quang",
        "ta",
        "tang",
        "thach",
        "thai",
        "tieu",
        "ton",
        "tong",
        "tran",
        "trieu",
        "trinh",
        "truong",
        "van",
        "vi",
        "vo",
        "vong",
        "vu",
        "vuong",
    }
)

#: Han surnames used for CJK guard and non-spaced family-first splitting.
CJK_SCRIPT_SURNAMES: frozenset[str] = frozenset(
    "王李张張刘劉陈陳杨楊黄黃赵趙吴吳周徐孙孫马馬朱胡郭何高林罗羅郑鄭"
    "梁谢謝宋唐许許韩韓冯馮邓鄧曹彭曾肖蕭田董袁潘于蒋蔣蔡余杜叶葉程苏蘇"
    "魏吕呂丁任沈姚卢盧姜崔钟鍾谭譚陆陸汪范金石廖贾賈夏韦韋付方白邹鄒孟"
    "熊秦邱江尹薛闫閆段雷侯龙龍史陶黎贺賀顾顧毛郝龚龔邵万萬钱錢严嚴赖賴"
    "武戴莫孔向汤湯"
)

CJK_COMPOUND_SCRIPT_SURNAMES: frozenset[str] = frozenset(
    {
        "欧阳",
        "歐陽",
        "司马",
        "司馬",
        "上官",
        "诸葛",
        "諸葛",
        "皇甫",
        "东方",
        "東方",
        "令狐",
        "慕容",
        "南宫",
        "南宮",
        "宇文",
        "长孙",
        "長孫",
        "夏侯",
        "公孙",
        "公孫",
        "尉迟",
        "尉遲",
        "宗政",
        "濮阳",
        "濮陽",
        "公羊",
        "赫连",
        "赫連",
        "澹台",
        "澹臺",
        "申屠",
    }
)

HANGUL_SCRIPT_SURNAMES: frozenset[str] = frozenset(
    "김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구"
    "민진지엄채원천방공현함변염류"
)

HANGUL_COMPOUND_SCRIPT_SURNAMES: frozenset[str] = frozenset(
    {"남궁", "황보", "제갈", "선우", "사공", "서문", "독고", "동방"}
)

COMMON_EAST_SE_ASIAN_SURNAMES: frozenset[str] = (
    CHINESE_SURNAMES
    | KOREAN_SURNAMES
    | VIETNAMESE_SURNAMES
    | CJK_SCRIPT_SURNAMES
    | CJK_COMPOUND_SCRIPT_SURNAMES
    | HANGUL_SCRIPT_SURNAMES
    | HANGUL_COMPOUND_SCRIPT_SURNAMES
)

# ── Unicode normalization ───────────────────────────────────────────────────

_SPECIAL_LATIN = str.maketrans(
    {
        "đ": "d",
        "Đ": "D",
        "ø": "o",
        "Ø": "O",
        "ł": "l",
        "Ł": "L",
        "ß": "ss",
        "ẞ": "SS",
        "æ": "ae",
        "Æ": "AE",
        "œ": "oe",
        "Œ": "OE",
        "ı": "i",
        "ð": "d",
        "Ð": "D",
        "þ": "th",
        "Þ": "TH",
        "ħ": "h",
        "Ħ": "H",
        "ŧ": "t",
        "Ŧ": "T",
        "ŋ": "n",
        "Ŋ": "N",
        "ƒ": "f",
        "Ƒ": "F",
        "ĳ": "ij",
        "Ĳ": "IJ",
        "’": "'",
        "‘": "'",
        "ʼ": "'",
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
    }
)

_ARABIC_TASHKEEL = re.compile(r"[\u064b-\u065f\u0670]")
_ORCID_PREFIX_RE = re.compile(
    r"^\s*(?:https?://(?:orcid\.org/)?|orcid\.org/)", re.IGNORECASE
)
_PAREN_RE = re.compile(r"\s*\([^)]*\)")
_WS_RE = re.compile(r"\s+")
_SEP_RE = re.compile(r"[\s.\-]+")
_COMPRESSED_INITIALS = re.compile(r"[A-Z]{2,}")
_ALL_HAN_RE = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+$")
_ALL_HANGUL_RE = re.compile(r"^[\uac00-\ud7af]+$")


_LATIN_EXT_END = 0x024F
_LATIN_EXT_ADD_START = 0x1E00
_LATIN_EXT_ADD_END = 0x1EFF
_GREEK_CYRILLIC_START = 0x0370
_GREEK_CYRILLIC_END = 0x052F
_HANGUL_SYLLABLE_START = 0xAC00
_HANGUL_SYLLABLE_END = 0xD7AF
_MIN_PAIR_TOKENS = 2
_MAX_CJK_NAME_LEN = 4
_MIN_COMPOUND_CJK_LEN = 3


def _is_latin_codepoint(code: int) -> bool:
    return code <= _LATIN_EXT_END or _LATIN_EXT_ADD_START <= code <= _LATIN_EXT_ADD_END


def _is_strippable_diacritic_base(ch: str) -> bool:
    """Whether combining marks attached to ``ch`` should be stripped.

    Strips marks from Latin, Greek, and Cyrillic bases (accented names such as
    ``É``, ``Nguyễn``, ``ά``) while preserving Hangul Jamo, Japanese kana
    voicing marks (``が`` stays distinct from ``か``), and Indic/Thai/Hebrew
    scripts.
    """
    code = ord(ch)
    return (
        _is_latin_codepoint(code)
        or _GREEK_CYRILLIC_START <= code <= _GREEK_CYRILLIC_END
    )


def _strip_selective_marks(text: str) -> str:
    """Decompose only Latin/Greek/Cyrillic marks and keep other scripts intact."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if _HANGUL_SYLLABLE_START <= code <= _HANGUL_SYLLABLE_END:
            out.append(ch)
            continue
        decomposed = unicodedata.normalize("NFKD", ch)
        if len(decomposed) == 1:
            out.append(decomposed)
            continue
        base = decomposed[0]
        if _is_strippable_diacritic_base(base):
            out.append(
                "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
            )
        else:
            # Keep kana voicing marks, Indic matras, Hebrew points, etc. intact.
            out.append(unicodedata.normalize("NFC", ch))
    return "".join(out)


def fold_text(raw: str | None) -> str:
    """Normalize text for comparison while preserving non-Latin scripts.

    Applies NFKC (fullwidth forms and Hangul compatibility), maps Vietnamese
    ``Đ``/``đ`` and other non-decomposing Latin characters, strips combining
    marks selectively from Latin/Greek/Cyrillic letters, removes optional
    Arabic harakat, and casefolds.
    """
    if not raw:
        return ""
    text = unicodedata.normalize("NFKC", raw)
    text = text.translate(_SPECIAL_LATIN)
    text = unicodedata.normalize("NFC", text)
    text = _ARABIC_TASHKEEL.sub("", text)
    text = _strip_selective_marks(text)
    return text.casefold()


def norm_text(raw: str | None) -> str:
    """Return a compact alphanumeric comparison key preserving non-Latin scripts.

    Unlike ASCII-only stripping, ``"王伟"``, ``"김민재"``, ``"山田太郎"``, and
    ``"Александр"`` retain their script characters instead of collapsing to
    ``""``.
    """
    if not raw:
        return ""
    folded = fold_text(raw)
    return "".join(ch for ch in folded if ch.isalnum())


def bare_orcid(raw: str | None) -> str | None:
    """Return a lower-cased bare ORCID iD, or ``None`` when empty."""
    if not raw:
        return None
    out = _ORCID_PREFIX_RE.sub("", raw.strip()).lower()
    return out or None


def has_non_latin(raw: str | None) -> bool:
    """Whether ``raw`` contains non-Latin letter characters."""
    if not raw:
        return False
    return any(ch.isalpha() and not _is_latin_codepoint(ord(ch)) for ch in raw)


def indel_ratio(left: str, right: str) -> float:
    """Compute Levenshtein InDel similarity ratio (substitution cost 2).

    Matches ``python-Levenshtein.ratio`` without an external dependency:
    ``"jbfvanerp"`` vs ``"jbvanerp"`` returns ``0.9412`` and ``"jwang"`` vs
    ``"wwang"`` returns ``0.8000``.
    """
    if left == right:
        return 1.0
    len_l, len_r = len(left), len(right)
    total = len_l + len_r
    if total == 0:
        return 1.0
    if len_l == 0 or len_r == 0:
        return 0.0
    prev = list(range(len_r + 1))
    for i, ch_l in enumerate(left, 1):
        curr = [i]
        for j, ch_r in enumerate(right, 1):
            cost = 0 if ch_l == ch_r else 2
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return (total - prev[len_r]) / total


# ── Titles, suffixes, particles, and patronymics ────────────────────────────

_TITLES: frozenset[str] = frozenset(
    {
        "dr",
        "drs",
        "mr",
        "mrs",
        "ms",
        "miss",
        "mx",
        "mw",
        "prof",
        "professor",
        "sir",
        "dame",
        "lord",
        "lady",
        "ing",
        "ir",
        "rev",
        "fr",
        "sr",
        "hr",
        "m",
        "mme",
        "mlle",
    }
)

_SUFFIXES: frozenset[str] = frozenset(
    {
        "jr",
        "sr",
        "ii",
        "iii",
        "iv",
        "v",
        "phd",
        "md",
        "msc",
        "bsc",
        "meng",
        "dphil",
        "esq",
        "frs",
        "fieee",
    }
)

_PARTICLES: frozenset[str] = frozenset(
    {
        "de",
        "van",
        "von",
        "der",
        "den",
        "la",
        "le",
        "del",
        "della",
        "di",
        "da",
        "dos",
        "das",
        "do",
        "du",
        "des",
        "ter",
        "ten",
        "el",
        "al",
        "abu",
        "st",
        "saint",
    }
)

#: Patronymic connectors normalized to ``(canonical_connector, gender_group)``.
#: Gender groups prevent matching ``"binti"`` (daughter) with ``"bin"`` (son).
_PATRONYMIC_CONNECTORS: dict[str, tuple[str, str | None]] = {
    "bin": ("bin", "male"),
    "ibn": ("ibn", "male"),
    "ibnu": ("ibn", "male"),
    "binti": ("binti", "female"),
    "binte": ("binti", "female"),
    "bt": ("binti", "female"),
    "a/l": ("a/l", "male"),
    "a/p": ("a/p", "female"),
    "s/o": ("s/o", "male"),
    "d/o": ("d/o", "female"),
    "w/o": ("w/o", "female"),
    "anak": ("anak", None),
    "ak": ("anak", None),
}

_PLACEHOLDERS: frozenset[str] = frozenset(
    {"-", "–", "—", ".", "n/a", "fnu", "lnu", "unknown"}
)
_TOKEN_SPLIT_RE = re.compile(r"\s+")


def _clean_display(raw: str | None) -> str:
    if not raw:
        return ""
    text = unicodedata.normalize("NFKC", raw).translate(_SPECIAL_LATIN)
    text = _PAREN_RE.sub("", text)
    return _WS_RE.sub(" ", text).strip()


def _strip_title_dot(token: str) -> str:
    return token.lower().rstrip(".")


def _strip_titles_and_suffixes(tokens: list[str]) -> list[str]:
    """Remove leading honorifics and trailing degree/generational suffixes."""
    out = [t for t in tokens if t and t.lower() not in _PLACEHOLDERS]
    while out and (
        (_strip_title_dot(out[0]) in _TITLES and _strip_title_dot(out[0]) != "m")
        and (len(out) > 1)
    ):
        # Preserve single-letter tokens like "M." or "A." as initials.
        if len(out[0].rstrip(".")) == 1:
            break
        out.pop(0)
    while out and len(out) > 1 and _strip_title_dot(out[-1]) in _SUFFIXES:
        out.pop()
    return out


def _canonical_connector(token: str) -> tuple[str, str | None] | None:
    low = token.lower().rstrip(".")
    return _PATRONYMIC_CONNECTORS.get(low)


def _extract_patronymic(
    tokens: list[str],
) -> tuple[list[str], list[str], str | None, str | None] | None:
    """Split tokens around a Malay/Indonesian/Arabic/Tamil patronymic connector.

    Returns ``(given_tokens, family_tokens, connector, gender)`` or ``None``.
    """
    for idx, tok in enumerate(tokens):
        conn = _canonical_connector(tok)
        if conn is not None and 0 < idx < len(tokens) - 1:
            return tokens[:idx], tokens[idx + 1 :], conn[0], conn[1]
    return None


def _given_and_initials(given: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Extract normalized full given tokens and ordered initials."""
    fulls: list[str] = []
    initials: list[str] = []
    for raw_tok in _SEP_RE.split(given.strip()):
        tok = raw_tok.strip("'\"")
        if not tok or tok.lower() in _PLACEHOLDERS:
            continue
        folded = norm_text(tok)
        if not folded:
            continue
        if len(tok) == 1 and tok.isascii():
            initials.append(folded)
        elif _COMPRESSED_INITIALS.fullmatch(tok):
            initials.extend(folded)
        else:
            fulls.append(folded)
            initials.append(folded[0])
    return tuple(fulls), tuple(initials)


def _family_tokens(family: str) -> tuple[str, ...]:
    toks: list[str] = []
    for raw_tok in _SEP_RE.split(family.strip()):
        tok = raw_tok.strip("'\"")
        if not tok or tok.lower() in _PLACEHOLDERS:
            continue
        folded = norm_text(tok)
        if folded:
            toks.append(folded)
    return tuple(toks)


# ── Structured name representation ──────────────────────────────────────────


@dataclass(frozen=True)
class NameForms:
    """Canonical normalized forms derived from a person name."""

    given: tuple[str, ...]
    initials: tuple[str, ...]
    family: tuple[str, ...]
    given_joined: str
    initials_family: str
    initials_family_tight: str
    full: str
    full_reversed: str
    full_compact: str
    full_reversed_compact: str
    first_initial_family: str
    family_only: str
    initials_forms: frozenset[str]
    is_mononym: bool = False
    patronymic_connector: str | None = None
    patronymic_gender: str | None = None
    raw_compact: str = ""
    non_latin: bool = False
    family_first_origin: bool = False

    @property
    def family_len(self) -> int:
        return len("".join(self.family))


def _build_name_forms(
    given_raw: str,
    family_raw: str,
    *,
    patronymic_connector: str | None = None,
    patronymic_gender: str | None = None,
    raw_display: str = "",
    family_first_origin: bool = False,
) -> NameForms:
    fulls, initials = _given_and_initials(given_raw)
    fam_toks = _family_tokens(family_raw)
    fam = " ".join(fam_toks)
    fam_compact = "".join(fam_toks)
    given_joined = "".join(fulls)
    # Include single-letter initials in the compact given representation only
    # when full given tokens are absent.
    raw_given_compact = given_joined or "".join(initials)
    spaced = f"{' '.join(initials)} {fam}" if initials and fam else ""
    tight = f"{''.join(initials)} {fam}" if initials and fam else ""
    is_mononym = bool(fam_toks) and not fulls and not initials
    full_compact = (
        f"{raw_given_compact}{fam_compact}" if raw_given_compact and fam_compact else ""
    )
    full_reversed_compact = (
        f"{fam_compact}{raw_given_compact}" if raw_given_compact and fam_compact else ""
    )
    raw_compact = (
        norm_text(raw_display) if raw_display else (full_compact or fam_compact)
    )
    non_latin = (
        has_non_latin(given_raw)
        or has_non_latin(family_raw)
        or has_non_latin(raw_display)
    )
    return NameForms(
        given=fulls,
        initials=initials,
        family=fam_toks,
        given_joined=given_joined,
        initials_family=spaced,
        initials_family_tight=tight,
        full=" ".join((*fulls, *fam_toks)) if fulls and fam else "",
        full_reversed=" ".join((*fam_toks, *fulls)) if fulls and fam else "",
        full_compact=full_compact,
        full_reversed_compact=full_reversed_compact,
        first_initial_family=f"{initials[0]} {fam}" if initials and fam else "",
        family_only=fam,
        initials_forms=frozenset(f for f in (spaced, tight) if f),
        is_mononym=is_mononym,
        patronymic_connector=patronymic_connector,
        patronymic_gender=patronymic_gender,
        raw_compact=raw_compact,
        non_latin=non_latin,
        family_first_origin=family_first_origin,
    )


def _split_cjk_unspaced(text: str) -> tuple[str, str] | None:
    """Split a contiguous Han or Hangul name into ``(given, family)``."""
    if (
        _ALL_HAN_RE.fullmatch(text)
        and _MIN_PAIR_TOKENS <= len(text) <= _MAX_CJK_NAME_LEN
    ):
        if (
            len(text) >= _MIN_COMPOUND_CJK_LEN
            and text[:2] in CJK_COMPOUND_SCRIPT_SURNAMES
        ):
            return text[2:], text[:2]
        return text[1:], text[:1]
    if (
        _ALL_HANGUL_RE.fullmatch(text)
        and _MIN_PAIR_TOKENS <= len(text) <= _MAX_CJK_NAME_LEN
    ):
        if (
            len(text) >= _MIN_COMPOUND_CJK_LEN
            and text[:2] in HANGUL_COMPOUND_SCRIPT_SURNAMES
        ):
            return text[2:], text[:2]
        if text[0] in HANGUL_SCRIPT_SURNAMES:
            return text[1:], text[:1]
    return None


def _split_western_tokens(tokens: list[str]) -> tuple[str, str]:
    """Split ``tokens`` into ``(given, family)``, keeping particles with family."""
    if not tokens:
        return "", ""
    if len(tokens) == 1:
        return "", tokens[0]
    family_parts = [tokens[-1]]
    given_parts = tokens[:-1]
    while len(given_parts) > 1 and given_parts[-1].lower().rstrip(".") in _PARTICLES:
        # "Ben van Lier" stops here because len(given_parts) == 1 for "Ben".
        family_parts.insert(0, given_parts.pop())
    return " ".join(given_parts), " ".join(family_parts)


def _clean_given_block(given: str | None) -> tuple[str, str | None, str | None]:
    """Strip titles/placeholders and trailing patronymic connectors from a given block."""
    cleaned = _clean_display(given)
    if not cleaned:
        return "", None, None
    tokens = _strip_titles_and_suffixes(_TOKEN_SPLIT_RE.split(cleaned))
    if not tokens:
        return "", None, None
    connector: str | None = None
    gender: str | None = None
    if len(tokens) >= _MIN_PAIR_TOKENS:
        tail_conn = _canonical_connector(tokens[-1])
        if tail_conn is not None:
            connector, gender = tail_conn
            tokens = tokens[:-1]
    return " ".join(tokens), connector, gender


def _clean_family_block(family: str | None) -> tuple[str, str | None, str | None]:
    """Strip placeholders and leading patronymic connectors from a family block."""
    cleaned = _clean_display(family)
    if not cleaned:
        return "", None, None
    tokens = [
        t
        for t in _TOKEN_SPLIT_RE.split(cleaned)
        if t and t.lower() not in _PLACEHOLDERS
    ]
    if not tokens:
        return "", None, None
    connector: str | None = None
    gender: str | None = None
    if len(tokens) >= _MIN_PAIR_TOKENS:
        head_conn = _canonical_connector(tokens[0])
        if head_conn is not None:
            connector, gender = head_conn
            tokens = tokens[1:]
    return " ".join(tokens), connector, gender


def decompose_parts(given: str | None, family: str | None) -> NameForms:
    """Build :class:`NameForms` from explicit ``(given, family)`` fields."""
    g_clean, g_conn, g_gender = _clean_given_block(given)
    f_clean, f_conn, f_gender = _clean_family_block(family)
    # Handle patronymic connectors embedded inside the given or family string
    # (e.g. given="Nurul Aina", family="binti Ahmad" or given="Nurul binti Aina").
    connector = f_conn or g_conn
    gender = f_gender or g_gender
    if not f_clean and g_clean:
        tokens = _TOKEN_SPLIT_RE.split(g_clean)
        pat = _extract_patronymic(tokens)
        if pat is not None:
            g_toks, f_toks, connector, gender = pat
            g_clean = " ".join(g_toks)
            f_clean = " ".join(f_toks)
        else:
            f_clean = g_clean
            g_clean = ""
    elif (
        g_clean
        and f_clean
        and norm_text(g_clean) == norm_text(f_clean)
        and len(f_clean.split()) == 1
    ):
        # Placeholder-duplicated mononym: ("Suharto", "Suharto").
        g_clean = ""
    raw = " ".join(p for p in (g_clean, f_clean) if p)
    return _build_name_forms(
        g_clean,
        f_clean,
        patronymic_connector=connector,
        patronymic_gender=gender,
        raw_display=raw,
    )


def _decompose_display_primary(display: str) -> NameForms:
    cleaned = _clean_display(display)
    if not cleaned:
        return _build_name_forms("", "")

    if "," in cleaned:
        left, _, right = cleaned.partition(",")
        fam_raw, f_conn, f_gender = _clean_family_block(left)
        giv_raw, g_conn, g_gender = _clean_given_block(right)
        # Re-attach trailing particles from "Erp, dr. J.B.F. van" -> ("J.B.F.", "van Erp").
        g_tokens = _TOKEN_SPLIT_RE.split(giv_raw) if giv_raw else []
        trailing_particles: list[str] = []
        while len(g_tokens) > 1 and g_tokens[-1].lower().rstrip(".") in _PARTICLES:
            trailing_particles.insert(0, g_tokens.pop())
        if trailing_particles:
            fam_raw = " ".join((*trailing_particles, fam_raw)).strip()
            giv_raw = " ".join(g_tokens)
        connector = f_conn or g_conn
        gender = f_gender or g_gender
        return _build_name_forms(
            giv_raw,
            fam_raw,
            patronymic_connector=connector,
            patronymic_gender=gender,
            raw_display=f"{giv_raw} {fam_raw}".strip(),
        )

    tokens = _strip_titles_and_suffixes(_TOKEN_SPLIT_RE.split(cleaned))
    if not tokens:
        return _build_name_forms("", "")

    # Check patronymic connector before generic splitting.
    pat = _extract_patronymic(tokens)
    if pat is not None:
        g_toks, f_toks, connector, gender = pat
        g_clean = " ".join(g_toks)
        f_clean = " ".join(f_toks)
        return _build_name_forms(
            g_clean,
            f_clean,
            patronymic_connector=connector,
            patronymic_gender=gender,
            raw_display=cleaned,
        )

    if len(tokens) == 1:
        cjk_split = _split_cjk_unspaced(tokens[0])
        if cjk_split is not None:
            g_cjk, f_cjk = cjk_split
            return _build_name_forms(
                g_cjk,
                f_cjk,
                raw_display=tokens[0],
                family_first_origin=True,
            )
        return _build_name_forms("", tokens[0], raw_display=tokens[0])

    # Unspaced-style Western/Latin display string: "Given [Middle] Family".
    g_str, f_str = _split_western_tokens(tokens)
    return _build_name_forms(g_str, f_str, raw_display=cleaned)


def _reversed_hypothesis(display: str) -> NameForms | None:
    """Alternate Family-Given parse for comma-less multi-token names."""
    cleaned = _clean_display(display)
    if not cleaned or "," in cleaned:
        return None
    tokens = _strip_titles_and_suffixes(_TOKEN_SPLIT_RE.split(cleaned))
    if len(tokens) < _MIN_PAIR_TOKENS or _extract_patronymic(tokens) is not None:
        return None
    # Treat first token as family, remaining tokens as given ("Zhang Wei-Ming",
    # "Nguyen Thi Hoa", "Kim Min Jae").
    return _build_name_forms(
        " ".join(tokens[1:]),
        tokens[0],
        raw_display=cleaned,
        family_first_origin=True,
    )


def decompose_person_name(
    name: str | None = None,
    *,
    given: str | None = None,
    family: str | None = None,
) -> NameForms:
    """Decompose a person name from explicit parts or a display string."""
    if given is not None or family is not None:
        return decompose_parts(given, family)
    if not name:
        return _build_name_forms("", "")
    return _decompose_display_primary(name)


def parse_person_name_variants(
    name: str | None = None,
    *,
    given: str | None = None,
    family: str | None = None,
) -> tuple[NameForms, ...]:
    """Return the primary parse plus a Family-Given alternate when applicable."""
    if given is not None or family is not None:
        return (decompose_parts(given, family),)
    if not name:
        return (_build_name_forms("", ""),)
    primary = _decompose_display_primary(name)
    alt = _reversed_hypothesis(name)
    if alt is not None and (alt.family != primary.family or alt.given != primary.given):
        return (primary, alt)
    return (primary,)


# ── Surname guard ───────────────────────────────────────────────────────────


def is_common_surname(
    family: str | None,
    given: str | None = None,
    *,
    common_surnames: AbstractSet[str] = COMMON_EAST_SE_ASIAN_SURNAMES,
    check_given: bool = False,
) -> bool:
    """Return whether ``family`` (or optionally ``given``) is a common surname.

    Unlike checking the given name unconditionally, ``given`` is only tested
    when ``check_given=True`` (for example under a reversed Family-Given
    hypothesis), so Western names like ``"Lee Johnson"`` or ``"Han Jansen"``
    are not falsely guarded.
    """
    if family:
        compact = norm_text(family)
        if compact in common_surnames:
            return True
        if family in common_surnames:
            return True
        fam_toks = list(_family_tokens(family))
        # Skip leading nobiliary particles (e.g. Dutch "van Erp", Portuguese
        # "do Carmo") so they do not trigger surname guards on non-Asian names.
        while len(fam_toks) > 1 and fam_toks[0] in _PARTICLES:
            fam_toks.pop(0)
        for tok in fam_toks:
            if tok in common_surnames:
                return True
    if check_given and given:
        first_tok = norm_text(_TOKEN_SPLIT_RE.split(given.strip(), 1)[0])
        if first_tok and first_tok in common_surnames:
            return True
    return False


# ── Policy & result models ──────────────────────────────────────────────────


@dataclass(frozen=True)
class PersonMatchPolicy:
    """Application-level controls for person-name matching.

    Mirrors :class:`~bibliocanon.rules.FusionPolicy`: callers pick which rungs
    run, which rungs auto-accept versus queue for manual review, and how strict
    the surname guard and length-aware fuzzy thresholds are.
    """

    rungs: tuple[str, ...] = DEFAULT_RUNGS
    auto_accept_rungs: frozenset[str] = DEFAULT_AUTO_ACCEPT_RUNGS
    evidence_auto_accept_rungs: frozenset[str] = DEFAULT_EVIDENCE_AUTO_ACCEPT_RUNGS
    allow_reversed_order: bool = True
    allow_joined_given: bool = True
    ignore_patronymic_connector: bool = True
    check_patronymic_gender: bool = True
    allow_mononym_matching: bool = True
    mononym_allows_family_fallback: bool = False
    guard_common_surnames: bool = True
    guard_given_as_surname: bool = False
    common_surnames: frozenset[str] = COMMON_EAST_SE_ASIAN_SURNAMES
    fuzzy_thresholds: tuple[tuple[int, float], ...] = DEFAULT_FUZZY_THRESHOLDS
    fuzzy_default_threshold: float = DEFAULT_FUZZY_THRESHOLD
    fuzzy_require_same_first_initial: bool = True
    fuzzy_min_initials: int = 2
    fuzzy_allow_common_surnames: bool = False
    family_unique_allow_common_surnames: bool = False
    confidence_by_method: Mapping[str, float] = field(
        default_factory=lambda: dict(DEFAULT_CONFIDENCE)
    )
    method_rank: Mapping[str, int] = field(
        default_factory=lambda: dict(DEFAULT_METHOD_RANK)
    )

    def fuzzy_threshold(self, surname_len: int) -> float:
        """Return the minimum InDel ratio for a surname of length ``surname_len``."""
        for max_len, threshold in sorted(self.fuzzy_thresholds):
            if surname_len <= max_len:
                return threshold
        return self.fuzzy_default_threshold

    def confidence(self, method: str) -> float:
        """Return the configured confidence score for ``method``."""
        return self.confidence_by_method.get(method, 0.0)

    def rank(self, method: str) -> int:
        """Return the aggregation priority rank for ``method``."""
        return self.method_rank.get(method, 0)

    @classmethod
    def balanced(cls) -> PersonMatchPolicy:
        """Balanced policy matching OJB's auto-accept + bulk-review split."""
        return cls()

    @classmethod
    def strict(cls) -> PersonMatchPolicy:
        """Strict policy: only ORCID and exact full-name auto-accept."""
        return cls(
            rungs=(
                METHOD_ORCID,
                METHOD_NAME_EXACT,
                METHOD_NAME_REVERSED,
                METHOD_GIVEN_JOINED,
                METHOD_INITIALS,
            ),
            auto_accept_rungs=frozenset({METHOD_ORCID, METHOD_NAME_EXACT}),
            evidence_auto_accept_rungs=frozenset(),
            allow_mononym_matching=False,
        )

    @classmethod
    def permissive(cls) -> PersonMatchPolicy:
        """Permissive policy enabling every rung with looser auto-accept."""
        return cls(
            auto_accept_rungs=frozenset(
                {
                    METHOD_ORCID,
                    METHOD_NAME_EXACT,
                    METHOD_NAME_REVERSED,
                    METHOD_GIVEN_JOINED,
                    METHOD_INITIALS,
                    METHOD_MONONYM,
                }
            ),
            evidence_auto_accept_rungs=frozenset({METHOD_FAMILY_UNIQUE, METHOD_FUZZY}),
        )

    def to_json(self) -> dict[str, Any]:
        """Serialize the policy to JSON-compatible primitives."""
        return {
            "rungs": list(self.rungs),
            "auto_accept_rungs": sorted(self.auto_accept_rungs),
            "evidence_auto_accept_rungs": sorted(self.evidence_auto_accept_rungs),
            "allow_reversed_order": self.allow_reversed_order,
            "allow_joined_given": self.allow_joined_given,
            "ignore_patronymic_connector": self.ignore_patronymic_connector,
            "check_patronymic_gender": self.check_patronymic_gender,
            "allow_mononym_matching": self.allow_mononym_matching,
            "mononym_allows_family_fallback": self.mononym_allows_family_fallback,
            "guard_common_surnames": self.guard_common_surnames,
            "guard_given_as_surname": self.guard_given_as_surname,
            "fuzzy_thresholds": [list(item) for item in self.fuzzy_thresholds],
            "fuzzy_default_threshold": self.fuzzy_default_threshold,
            "fuzzy_require_same_first_initial": self.fuzzy_require_same_first_initial,
            "fuzzy_min_initials": self.fuzzy_min_initials,
            "fuzzy_allow_common_surnames": self.fuzzy_allow_common_surnames,
            "family_unique_allow_common_surnames": (
                self.family_unique_allow_common_surnames
            ),
            "confidence_by_method": dict(self.confidence_by_method),
            "method_rank": dict(self.method_rank),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> PersonMatchPolicy:
        """Reconstruct a policy from JSON produced by :meth:`to_json`."""
        thresholds = data.get("fuzzy_thresholds")
        return cls(
            rungs=tuple(data.get("rungs", DEFAULT_RUNGS)),
            auto_accept_rungs=frozenset(
                data.get("auto_accept_rungs", DEFAULT_AUTO_ACCEPT_RUNGS)
            ),
            evidence_auto_accept_rungs=frozenset(
                data.get(
                    "evidence_auto_accept_rungs", DEFAULT_EVIDENCE_AUTO_ACCEPT_RUNGS
                )
            ),
            allow_reversed_order=bool(data.get("allow_reversed_order", True)),
            allow_joined_given=bool(data.get("allow_joined_given", True)),
            ignore_patronymic_connector=bool(
                data.get("ignore_patronymic_connector", True)
            ),
            check_patronymic_gender=bool(data.get("check_patronymic_gender", True)),
            allow_mononym_matching=bool(data.get("allow_mononym_matching", True)),
            mononym_allows_family_fallback=bool(
                data.get("mononym_allows_family_fallback", False)
            ),
            guard_common_surnames=bool(data.get("guard_common_surnames", True)),
            guard_given_as_surname=bool(data.get("guard_given_as_surname", False)),
            fuzzy_thresholds=(
                tuple((int(pair[0]), float(pair[1])) for pair in thresholds)
                if thresholds is not None
                else DEFAULT_FUZZY_THRESHOLDS
            ),
            fuzzy_default_threshold=float(
                data.get("fuzzy_default_threshold", DEFAULT_FUZZY_THRESHOLD)
            ),
            fuzzy_require_same_first_initial=bool(
                data.get("fuzzy_require_same_first_initial", True)
            ),
            fuzzy_min_initials=int(data.get("fuzzy_min_initials", 2)),
            fuzzy_allow_common_surnames=bool(
                data.get("fuzzy_allow_common_surnames", False)
            ),
            family_unique_allow_common_surnames=bool(
                data.get("family_unique_allow_common_surnames", False)
            ),
            confidence_by_method=dict(
                data.get("confidence_by_method", DEFAULT_CONFIDENCE)
            ),
            method_rank=dict(data.get("method_rank", DEFAULT_METHOD_RANK)),
        )


@dataclass(frozen=True)
class PersonCandidate:
    """One author entry on either side of a match comparison."""

    id: str | None = None
    name: str | None = None
    given: str | None = None
    family: str | None = None
    orcid: str | None = None
    affiliations: tuple[str, ...] = ()
    coauthors: tuple[str, ...] = ()


@dataclass(frozen=True)
class PersonMatch:
    """Outcome of matching a target person against one candidate."""

    candidate: PersonCandidate
    method: str
    confidence: float
    decision: Literal["auto", "review"]
    reasons: tuple[str, ...] = ()
    fuzzy_ratio: float | None = None
    corroborated: bool = False


@dataclass(frozen=True)
class PersonAggregate:
    """Aggregated primary match across multiple works for one person."""

    candidate: PersonCandidate
    method: str
    confidence: float
    decision: Literal["auto", "review"]
    conflicts: int
    n_matches: int


# ── Matching engine ─────────────────────────────────────────────────────────


def _unique_key(candidate: PersonCandidate) -> str:
    if candidate.id:
        return candidate.id
    fallback = f"{candidate.given or ''} {candidate.family or ''}"
    return f"n:{norm_text(candidate.name or fallback)}"


def _corroboration_reasons(
    target: PersonCandidate, candidate: PersonCandidate
) -> tuple[str, ...]:
    reasons: list[str] = []
    if target.affiliations and candidate.affiliations:
        t_affs = {norm_text(a) for a in target.affiliations if norm_text(a)}
        c_affs = {norm_text(a) for a in candidate.affiliations if norm_text(a)}
        if t_affs & c_affs:
            reasons.append("corroborated_affiliation")
    if target.coauthors and candidate.coauthors:
        t_co = {norm_text(c) for c in target.coauthors if norm_text(c)}
        c_co = {norm_text(c) for c in candidate.coauthors if norm_text(c)}
        if t_co & c_co:
            reasons.append("corroborated_coauthors")
    return tuple(reasons)


def _patronymic_compatible(
    left: NameForms, right: NameForms, policy: PersonMatchPolicy
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    lc, rc = left.patronymic_connector, right.patronymic_connector
    if not lc and not rc:
        return True, reasons
    if lc and rc:
        if (
            policy.check_patronymic_gender
            and left.patronymic_gender
            and right.patronymic_gender
            and left.patronymic_gender != right.patronymic_gender
        ):
            return False, reasons
        if lc != rc:
            reasons.append("patronymic_normalized")
        return True, reasons
    if policy.ignore_patronymic_connector:
        reasons.append("patronymic_normalized")
        return True, reasons
    return False, reasons


def _decision_for(
    method: str,
    policy: PersonMatchPolicy,
    *,
    corroborated: bool,
    reordered: bool = False,
) -> Literal["auto", "review"]:
    if method in policy.auto_accept_rungs:
        if (
            reordered
            and method != METHOD_NAME_EXACT
            and METHOD_NAME_REVERSED not in policy.auto_accept_rungs
        ):
            if (
                corroborated
                and METHOD_NAME_REVERSED in policy.evidence_auto_accept_rungs
            ):
                return "auto"
            return "review"
        return "auto"
    if corroborated and method in policy.evidence_auto_accept_rungs:
        return "auto"
    return "review"


def _full_given_conflicts(left: NameForms, right: NameForms) -> bool:
    """True when both sides carry full given names that contradict each other.

    Prevents ``"Wei Wang"`` and ``"Wu Wang"`` (or ``"John Smith"`` and
    ``"James Smith"``) from falsely matching on shared initials ``"w wang"``
    or ``"j smith"``.
    """
    if not left.given or not right.given:
        return False
    # Allow one side to have fewer full tokens (e.g. "Jan AGM" vs "Jan A. G. M.").
    return any(
        l_tok != r_tok for l_tok, r_tok in zip(left.given, right.given, strict=False)
    )


def _same_joined_given(left: NameForms, right: NameForms) -> bool:
    """True when hyphenated/spaced given names equal their joined form."""
    if not left.given or not right.given:
        return False
    if left.given == right.given:
        return False
    return left.given_joined != "" and left.given_joined == right.given_joined


def _is_guarded_common(
    forms: NameForms,
    policy: PersonMatchPolicy,
    *,
    is_reversed: bool = False,
) -> bool:
    if not policy.guard_common_surnames:
        return False
    check_given = policy.guard_given_as_surname or is_reversed
    return is_common_surname(
        forms.family_only,
        " ".join(forms.given),
        common_surnames=policy.common_surnames,
        check_given=check_given,
    )


type _RungHit = tuple[bool, list[str], float | None]


def _match_orcid_rung(
    target_orcid: str | None, candidate_orcid: str | None
) -> _RungHit:
    if target_orcid and candidate_orcid and target_orcid == candidate_orcid:
        return True, ["orcid_match"], None
    return False, [], None


def _match_exact_rung(
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    policy: PersonMatchPolicy,
) -> _RungHit:
    for cf in candidate_variants:
        ok, pat_reasons = _patronymic_compatible(target_forms, cf, policy)
        if not ok or (target_forms.is_mononym and cf.is_mononym):
            continue
        non_latin_pair = target_forms.non_latin or cf.non_latin
        script_match = (
            non_latin_pair
            and bool(target_forms.full_compact)
            and bool(cf.raw_compact)
            and target_forms.full_compact == cf.raw_compact
        )
        if (
            cf.family_first_origin
            and not target_forms.family_first_origin
            and not script_match
        ):
            continue
        token_match = (
            bool(target_forms.full) and bool(cf.full) and target_forms.full == cf.full
        )
        if token_match or script_match:
            reasons = ["script_preserved"] if non_latin_pair else []
            reasons.extend(pat_reasons)
            return True, reasons, None
    return False, [], None


def _match_reversed_rung(
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    policy: PersonMatchPolicy,
) -> _RungHit:
    if not policy.allow_reversed_order:
        return False, [], None
    for cf in candidate_variants:
        ok, pat_reasons = _patronymic_compatible(target_forms, cf, policy)
        if not ok or target_forms.is_mononym or cf.is_mononym:
            continue
        non_latin_pair = target_forms.non_latin or cf.non_latin
        token_match = (
            bool(target_forms.full_reversed)
            and bool(cf.full)
            and target_forms.full_reversed == cf.full
        ) or (
            bool(target_forms.full)
            and bool(cf.full_reversed)
            and target_forms.full == cf.full_reversed
        )
        script_match = (
            non_latin_pair
            and bool(target_forms.full_reversed_compact)
            and bool(cf.raw_compact)
            and target_forms.full_reversed_compact == cf.raw_compact
        )
        if token_match or script_match:
            reasons = ["reordered_order"]
            if non_latin_pair:
                reasons.append("script_preserved")
            reasons.extend(pat_reasons)
            return True, reasons, None
    return False, [], None


def _match_joined_given_rung(
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    policy: PersonMatchPolicy,
) -> _RungHit:
    if not policy.allow_joined_given:
        return False, [], None
    for cf in candidate_variants:
        ok, pat_reasons = _patronymic_compatible(target_forms, cf, policy)
        if not ok or target_forms.is_mononym or cf.is_mononym:
            continue
        if (
            target_forms.family
            and target_forms.family == cf.family
            and _same_joined_given(target_forms, cf)
        ):
            reasons = ["joined_given"]
            if cf.family_first_origin:
                reasons.append("reordered_order")
            reasons.extend(pat_reasons)
            return True, reasons, None
        if (
            policy.allow_reversed_order
            and target_forms.given_joined
            and cf.given_joined
            and target_forms.full_reversed_compact
            and cf.full_compact
            and target_forms.full_reversed_compact == cf.full_compact
        ):
            reasons = ["joined_given", "reordered_order", *pat_reasons]
            return True, reasons, None
    return False, [], None


def _match_initials_rung(
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    policy: PersonMatchPolicy,
) -> _RungHit:
    for cf in candidate_variants:
        ok, pat_reasons = _patronymic_compatible(target_forms, cf, policy)
        if not ok or target_forms.is_mononym or cf.is_mononym:
            continue
        if _full_given_conflicts(target_forms, cf):
            continue
        if target_forms.initials_forms & cf.initials_forms:
            reasons = ["reordered_order"] if cf.family_first_origin else []
            reasons.extend(pat_reasons)
            return True, reasons, None
    return False, [], None


def _match_mononym_rung(
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    policy: PersonMatchPolicy,
) -> _RungHit:
    if not policy.allow_mononym_matching or not target_forms.is_mononym:
        return False, [], None
    for cf in candidate_variants:
        if (
            cf.is_mononym
            and target_forms.family_only
            and target_forms.family_only == cf.family_only
        ):
            reasons = ["mononym"]
            if target_forms.non_latin or cf.non_latin:
                reasons.append("script_preserved")
            return True, reasons, None
        if (
            policy.mononym_allows_family_fallback
            and cf.family_only
            and target_forms.family_only == cf.family_only
        ):
            return True, ["mononym_family_fallback"], None
    return False, [], None


def _match_family_unique_rung(
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    peer_families: AbstractSet[str],
    policy: PersonMatchPolicy,
) -> _RungHit:
    if target_forms.is_mononym or len(target_forms.family_only) <= 1:
        return False, [], None
    if target_forms.family_only in peer_families:
        return False, [], None
    if not policy.family_unique_allow_common_surnames and _is_guarded_common(
        target_forms, policy
    ):
        return False, [], None
    for cf in candidate_variants:
        if cf.is_mononym:
            continue
        ok, pat_reasons = _patronymic_compatible(target_forms, cf, policy)
        if ok and cf.family == target_forms.family:
            reasons = ["reordered_order"] if cf.family_first_origin else []
            reasons.extend(pat_reasons)
            return True, reasons, None
    return False, [], None


def _match_fuzzy_rung(
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    policy: PersonMatchPolicy,
) -> _RungHit:
    if (
        target_forms.is_mononym
        or len(target_forms.family_only) <= 1
        or not target_forms.initials_family_tight
    ):
        return False, [], None
    if not policy.fuzzy_allow_common_surnames and _is_guarded_common(
        target_forms, policy
    ):
        return False, [], None
    threshold = policy.fuzzy_threshold(target_forms.family_len)
    target_fuzzy_key = "".join(target_forms.initials) + "".join(target_forms.family)
    for cf in candidate_variants:
        if cf.is_mononym or not cf.initials_family_tight:
            continue
        ok, pat_reasons = _patronymic_compatible(target_forms, cf, policy)
        if not ok or cf.family != target_forms.family:
            continue
        if (
            policy.fuzzy_require_same_first_initial
            and target_forms.initials
            and cf.initials
            and target_forms.initials[0] != cf.initials[0]
        ):
            continue
        if (
            max(len(target_forms.initials), len(cf.initials))
            < policy.fuzzy_min_initials
        ):
            continue
        cand_fuzzy_key = "".join(cf.initials) + "".join(cf.family)
        ratio = indel_ratio(target_fuzzy_key, cand_fuzzy_key)
        if ratio >= threshold:
            reasons = [f"fuzzy_ratio:{ratio:.3f}"]
            if cf.family_first_origin:
                reasons.append("reordered_order")
            reasons.extend(pat_reasons)
            return True, reasons, ratio
    return False, [], None


def _match_rung_on_pair(
    method: str,
    target_forms: NameForms,
    candidate_variants: Sequence[NameForms],
    target_orcid: str | None,
    candidate_orcid: str | None,
    peer_families: AbstractSet[str],
    policy: PersonMatchPolicy,
) -> _RungHit:
    if method == METHOD_ORCID:
        return _match_orcid_rung(target_orcid, candidate_orcid)
    if method == METHOD_NAME_EXACT:
        return _match_exact_rung(target_forms, candidate_variants, policy)
    if method == METHOD_NAME_REVERSED:
        return _match_reversed_rung(target_forms, candidate_variants, policy)
    if method == METHOD_GIVEN_JOINED:
        return _match_joined_given_rung(target_forms, candidate_variants, policy)
    if method == METHOD_INITIALS:
        return _match_initials_rung(target_forms, candidate_variants, policy)
    if method == METHOD_MONONYM:
        return _match_mononym_rung(target_forms, candidate_variants, policy)
    if method == METHOD_FAMILY_UNIQUE:
        return _match_family_unique_rung(
            target_forms, candidate_variants, peer_families, policy
        )
    if method == METHOD_FUZZY:
        return _match_fuzzy_rung(target_forms, candidate_variants, policy)
    return False, [], None


def _candidate_variants(candidate: PersonCandidate) -> tuple[NameForms, ...]:
    if candidate.given is not None or candidate.family is not None:
        return (decompose_parts(candidate.given, candidate.family),)
    return parse_person_name_variants(candidate.name)


_STRICT_AMBIGUITY_RUNGS = frozenset(
    {METHOD_ORCID, METHOD_NAME_EXACT, METHOD_NAME_REVERSED, METHOD_GIVEN_JOINED}
)


def match_person(
    target: PersonCandidate,
    candidates: Sequence[PersonCandidate],
    *,
    policy: PersonMatchPolicy | None = None,
    peer_families: AbstractSet[str] = frozenset(),
    orcid: str | None = None,
) -> PersonMatch | None:
    """Match ``target`` against one work's candidate list using ``policy``.

    Runs enabled rungs in ``policy.rungs`` order and returns the single
    unambiguous match, or ``None`` when unmatched or ambiguous.
    """
    active = policy or PersonMatchPolicy.balanced()
    target_orcid = bare_orcid(orcid or target.orcid)
    target_forms = decompose_person_name(
        target.name, given=target.given, family=target.family
    )
    prepared = [
        (cand, _candidate_variants(cand), bare_orcid(cand.orcid)) for cand in candidates
    ]
    norm_peers = {norm_text(p) for p in peer_families if norm_text(p)}
    # Also compare against space-joined peer families (e.g. "van erp").
    norm_peers |= {
        " ".join(_family_tokens(p)) for p in peer_families if _family_tokens(p)
    }

    for method in active.rungs:
        hits: list[tuple[PersonCandidate, list[str], float | None]] = []
        for cand, variants, cand_orcid in prepared:
            matched, reasons, ratio = _match_rung_on_pair(
                method,
                target_forms,
                variants,
                target_orcid,
                cand_orcid,
                norm_peers,
                active,
            )
            if matched:
                hits.append((cand, reasons, ratio))
        unique_keys = {_unique_key(cand) for cand, _r, _f in hits}
        if len(unique_keys) == 1:
            cand, reasons, ratio = hits[0]
            corr = _corroboration_reasons(target, cand)
            all_reasons = tuple(dict.fromkeys((*reasons, *corr)))
            corroborated = bool(corr)
            return PersonMatch(
                candidate=cand,
                method=method,
                confidence=active.confidence(method),
                decision=_decision_for(
                    method,
                    active,
                    corroborated=corroborated,
                    reordered="reordered_order" in all_reasons,
                ),
                reasons=all_reasons,
                fuzzy_ratio=ratio,
                corroborated=corroborated,
            )
        if len(unique_keys) > 1 and method in _STRICT_AMBIGUITY_RUNGS:
            return None
    return None


def score_person_pair(
    target: PersonCandidate,
    candidate: PersonCandidate,
    *,
    policy: PersonMatchPolicy | None = None,
    peer_families: AbstractSet[str] = frozenset(),
    orcid: str | None = None,
) -> PersonMatch | None:
    """Score a single ``(target, candidate)`` pair under ``policy``."""
    return match_person(
        target,
        (candidate,),
        policy=policy,
        peer_families=peer_families,
        orcid=orcid,
    )


def aggregate_person_matches(
    matches: Sequence[PersonMatch],
    *,
    policy: PersonMatchPolicy | None = None,
) -> PersonAggregate | None:
    """Pick the strongest match across a person's works and count conflicts."""
    if not matches:
        return None
    active = policy or PersonMatchPolicy.balanced()
    best_rank = max(active.rank(m.method) for m in matches)
    top = [m for m in matches if active.rank(m.method) == best_rank]
    counts: dict[str | None, int] = {}
    for item in top:
        counts[item.candidate.id] = counts.get(item.candidate.id, 0) + 1
    chosen_id = min(counts, key=lambda key: (-counts[key], key is None, str(key)))
    chosen = next(
        (m for m in top if m.candidate.id == chosen_id and m.decision == "auto"),
        next(m for m in top if m.candidate.id == chosen_id),
    )
    conflicts = len({m.candidate.id for m in matches} - {chosen_id} - {None})
    n_matches = sum(1 for m in matches if m.candidate.id == chosen_id)
    return PersonAggregate(
        candidate=chosen.candidate,
        method=chosen.method,
        confidence=chosen.confidence,
        decision=chosen.decision,
        conflicts=conflicts,
        n_matches=n_matches,
    )


__all__ = [
    "CHINESE_SURNAMES",
    "CJK_COMPOUND_SCRIPT_SURNAMES",
    "CJK_SCRIPT_SURNAMES",
    "COMMON_EAST_SE_ASIAN_SURNAMES",
    "DEFAULT_AUTO_ACCEPT_RUNGS",
    "DEFAULT_CONFIDENCE",
    "DEFAULT_EVIDENCE_AUTO_ACCEPT_RUNGS",
    "DEFAULT_FUZZY_THRESHOLD",
    "DEFAULT_FUZZY_THRESHOLDS",
    "DEFAULT_METHOD_RANK",
    "DEFAULT_RUNGS",
    "HANGUL_COMPOUND_SCRIPT_SURNAMES",
    "HANGUL_SCRIPT_SURNAMES",
    "KOREAN_SURNAMES",
    "METHOD_FAMILY_UNIQUE",
    "METHOD_FUZZY",
    "METHOD_GIVEN_JOINED",
    "METHOD_INITIALS",
    "METHOD_MONONYM",
    "METHOD_NAME_EXACT",
    "METHOD_NAME_REVERSED",
    "METHOD_ORCID",
    "VIETNAMESE_SURNAMES",
    "NameForms",
    "PersonAggregate",
    "PersonCandidate",
    "PersonMatch",
    "PersonMatchPolicy",
    "aggregate_person_matches",
    "bare_orcid",
    "decompose_person_name",
    "fold_text",
    "has_non_latin",
    "indel_ratio",
    "is_common_surname",
    "match_person",
    "norm_text",
    "parse_person_name_variants",
    "score_person_pair",
]
