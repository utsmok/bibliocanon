"""The project kind: grants and projects, named by funder and award code.

A project's key is an ``award`` identifier, ``<FUNDER>/<CODE>``: the funder's
short code from :data:`FUNDERS` and the award code in the funder's own form.
NIH codes drop the application type and the support year
(``5R01CA258298-05`` is ``NIH/R01CA258298``), so every year of one NIH grant
is one project.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

from pydantic import BaseModel

from .model import (
    Amount,
    Canonical,
    EntityKind,
    Facts,
    FieldProvenance,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    Strategy,
    Topic,
    dump,
)
from .rules import (
    FusionPolicy,
    authority,
    compare_amounts,
    compare_dates,
    compare_labels,
    compare_never,
    compare_orgs,
    compare_text,
    compare_urls,
    custom,
    topic_key,
    union,
)
from .vocab import award_key, text_key

if TYPE_CHECKING:
    from .record import SourceRecord


@dataclass(frozen=True)
class Funder:
    """A funder whose awards bibliocanon can key across sources."""

    code: str
    """The short code in ``award`` identifiers (``EC``, ``NIH``)."""
    rors: tuple[str, ...]
    """ROR ids of the funder and of the councils or institutes that award under its codes."""
    fundrefs: tuple[str, ...] = ()
    """Funder Registry DOIs of the same organizations."""
    names: tuple[str, ...] = ()
    """Short names and names that sources use, such as OpenAIRE's ``shortName``."""


FUNDERS: tuple[Funder, ...] = (
    Funder(
        "EC",
        rors=("00k4n6c32", "0472cxd90"),
        fundrefs=("10.13039/501100000780", "10.13039/501100000781"),
        names=("EC", "European Commission", "ERC", "European Research Council"),
    ),
    Funder(
        "NIH",
        rors=(
            "01cwqze88",
            "04w2jh416",
            "04xeg9z08",
            "00fq5cm18",
            "02jzrsm59",
            "049v75w11",
            "012pb6c26",
            "00baak391",
            "00fj8a872",
            "03wkg3b53",
            "040gcmg81",
            "04mhx6838",
            "01y3zfr79",
            "04q48ey07",
            "043z4tv69",
            "02xey9a22",
            "00adh9b73",
            "00190t495",
            "01s5ya894",
            "00j4k1h63",
            "006zn3t30",
            "00372qc85",
            "04byxyr05",
            "004a2wv92",
            "0060t0j89",
            "03jh5a977",
            "0493hgw16",
            "04vfsmv21",
            "04r5s4b52",
            "04pw6fb54",
        ),
        fundrefs=(
            "10.13039/100000002",
            "10.13039/100000025",
            "10.13039/100000026",
            "10.13039/100000027",
            "10.13039/100000049",
            "10.13039/100000050",
            "10.13039/100000051",
            "10.13039/100000052",
            "10.13039/100000053",
            "10.13039/100000054",
            "10.13039/100000055",
            "10.13039/100000056",
            "10.13039/100000057",
            "10.13039/100000060",
            "10.13039/100000061",
            "10.13039/100000062",
            "10.13039/100000064",
            "10.13039/100000065",
            "10.13039/100000066",
            "10.13039/100000069",
            "10.13039/100000070",
            "10.13039/100000071",
            "10.13039/100000072",
            "10.13039/100000092",
            "10.13039/100000093",
            "10.13039/100000096",
            "10.13039/100000098",
            "10.13039/100005440",
            "10.13039/100006108",
        ),
        names=(
            "NIH",
            "National Institutes of Health",
            "NIMH",
            "National Institute of Mental Health",
            "NIDA",
            "National Institute on Drug Abuse",
            "NIAAA",
            "National Institute on Alcohol Abuse and Alcoholism",
            "NIA",
            "National Institute on Aging",
            "NHLBI",
            "National Heart, Lung, and Blood Institute",
            "NHGRI",
            "National Human Genome Research Institute",
            "OD",
            "NIH Office of the Director",
            "NEI",
            "National Eye Institute",
            "NCI",
            "National Cancer Institute",
            "NIDCD",
            "National Institute on Deafness and Other Communication Disorders",
            "NINR",
            "National Institute of Nursing Research",
            "NIGMS",
            "National Institute of General Medical Sciences",
            "NIAID",
            "National Institute of Allergy and Infectious Diseases",
            "FIC",
            "Fogarty International Center",
            "John E. Fogarty International Center",
            "NIDDK",
            "National Institute of Diabetes and Digestive and Kidney Diseases",
            "NCCIH",
            "National Center for Complementary and Integrative Health",
            "NCCAM",
            "National Center for Complementary and Alternative Medicine",
            "NINDS",
            "National Institute of Neurological Disorders and Stroke",
            "NIEHS",
            "National Institute of Environmental Health Sciences",
            "NIAMS",
            "National Institute of Arthritis and Musculoskeletal and Skin Diseases",
            "NIBIB",
            "National Institute of Biomedical Imaging and Bioengineering",
            "NICHD",
            "Eunice Kennedy Shriver National Institute of Child Health and Human Development",
            "EKS NICHD",
            "NIDCR",
            "National Institute of Dental and Craniofacial Research",
            "NLM",
            "National Library of Medicine",
            "US NLM",
            "United States National Library of Medicine",
            "CIT",
            "Center for Information Technology",
            "NIMHD",
            "National Institute on Minority Health and Health Disparities",
            "NCMHD",
            "National Center on Minority Health and Health Disparities",
            "CC",
            "NIH Clinical Center",
            "CSR",
            "Center for Scientific Review",
            "NCATS",
            "National Center for Advancing Translational Sciences",
        ),
    ),
    Funder(
        "NSF",
        rors=("021nxhr62",),
        fundrefs=("10.13039/100000001",),
        names=("NSF", "National Science Foundation"),
    ),
    Funder(
        "UKRI",
        rors=(
            "001aqnf71",
            "03x94j517",
            "0439y7842",
            "02b5d8509",
            "00cwqg982",
            "03n0ht308",
            "0505m1554",
            "057g20z61",
            "05ar5fy68",
        ),
        fundrefs=(
            "10.13039/100014013",
            "10.13039/501100000265",
            "10.13039/501100000266",
            "10.13039/501100000270",
            "10.13039/501100000268",
            "10.13039/501100000269",
            "10.13039/501100000267",
            "10.13039/501100000271",
            "10.13039/501100006041",
        ),
        names=(
            "UKRI",
            "UK Research and Innovation",
            "MRC",
            "Medical Research Council",
            "EPSRC",
            "Engineering and Physical Sciences Research Council",
            "NERC",
            "Natural Environment Research Council",
            "BBSRC",
            "Biotechnology and Biological Sciences Research Council",
            "ESRC",
            "Economic and Social Research Council",
            "AHRC",
            "Arts and Humanities Research Council",
            "STFC",
            "Science and Technology Facilities Council",
            "Innovate UK",
        ),
    ),
    Funder(
        "WT",
        rors=("029chgv08",),
        fundrefs=("10.13039/100010269", "10.13039/100004440"),
        names=("WT", "Wellcome Trust", "Wellcome"),
    ),
    Funder(
        "NWO",
        rors=("04jsz6e67",),
        fundrefs=("10.13039/501100003246", "10.13039/501100003958"),
        names=(
            "NWO",
            "Nederlandse Organisatie voor Wetenschappelijk Onderzoek",
            "Netherlands Organisation for Scientific Research",
            "Dutch Foundation for Scientific Research",
            "STW",
            "Stichting voor de Technische Wetenschappen",
        ),
    ),
    Funder(
        "SSHRC",
        rors=("04j5jqy92",),
        fundrefs=("10.13039/501100000155",),
        names=("SSHRC", "Social Sciences and Humanities Research Council of Canada"),
    ),
    Funder(
        "ARC",
        rors=("05mmh0f86",),
        fundrefs=("10.13039/501100000923",),
        names=("ARC", "Australian Research Council"),
    ),
    Funder(
        "ANR",
        rors=("00rbzpz17",),
        fundrefs=("10.13039/501100001665",),
        names=(
            "ANR",
            "Agence Nationale de la Recherche",
            "French National Research Agency",
        ),
    ),
    Funder(
        "NSFC",
        rors=("01h0zpd94",),
        fundrefs=("10.13039/501100001809",),
        names=("NSFC", "National Natural Science Foundation of China"),
    ),
    Funder(
        "NHMRC",
        rors=("011kf5r70",),
        fundrefs=("10.13039/501100000925",),
        names=("NHMRC", "National Health and Medical Research Council"),
    ),
    Funder(
        "FWF",
        rors=("013tf3c58",),
        fundrefs=("10.13039/501100002428",),
        names=("FWF", "Austrian Science Fund"),
    ),
    Funder(
        "NRFSG",
        rors=(),
        fundrefs=("10.13039/501100001381",),
        names=("National Research Foundation Singapore",),
    ),
)
"""Funders with a short code. A funder outside this table is keyed by its
ROR id (``ror:05xg72x27``), else its Funder Registry DOI suffix."""

_BY_ROR = {ror: funder for funder in FUNDERS for ror in funder.rors}
_BY_FUNDREF = {doi: funder for funder in FUNDERS for doi in funder.fundrefs}
_BY_NAME = {text_key(name): funder for funder in FUNDERS for name in funder.names}
_NIH_CORE = re.compile(r"^\d?([A-Z]{1,2}\d{1,2}[A-Z]{2}\d{6})(?:-.*)?$")


def funder_code(
    *, ror: str | None = None, fundref: str | None = None, name: str | None = None
) -> str | None:
    """Return the funder part of an ``award`` identifier, or ``None`` when unknown.

    A ROR id or Funder Registry DOI outside :data:`FUNDERS` keys the funder
    by itself; a name keys it only through the table, because names are not
    unique.
    """
    ror_pid = Pid.of("ror", ror)
    fundref_pid = Pid.of("doi", fundref)
    if ror_pid is not None and ror_pid.value in _BY_ROR:
        return _BY_ROR[ror_pid.value].code
    if fundref_pid is not None and fundref_pid.value in _BY_FUNDREF:
        return _BY_FUNDREF[fundref_pid.value].code
    if name is not None and text_key(name) in _BY_NAME:
        return _BY_NAME[text_key(name)].code
    if ror_pid is not None:
        return f"ror:{ror_pid.value}"
    if fundref_pid is not None and fundref_pid.is_fundref:
        return f"fundref:{fundref_pid.value.removeprefix('10.13039/')}"
    return None


def award_code(funder: str, code: str) -> str | None:
    """Return ``code`` in the form that ``award`` identifiers of ``funder`` use."""
    key = award_key(code)
    if key is None:
        return None
    key = key.upper()
    if funder == "NIH" and (match := _NIH_CORE.match(key)):
        return match.group(1)
    return key


def award_pid(funder: str | None, code: str | None) -> Pid | None:
    """Return the ``award`` identifier for ``code`` of the funder with code ``funder``."""
    if funder is None or code is None:
        return None
    normalized = award_code(funder, code)
    if normalized is None:
        return None
    return Pid(scheme="award", value=f"{funder}/{normalized}")


class ProjectMetrics(BaseModel):
    """Counts that differ by source definition and are never combined."""

    works_count: int | None = None


def _project_facts(record: SourceRecord) -> ProjectFacts:
    facts = record.facts
    if not isinstance(facts, ProjectFacts):
        raise TypeError(f"{record.source} record {record.record_id} is not a project")
    return facts


def _same_org_ref(left: OrgRef, right: OrgRef) -> bool:
    if left.ror is not None and right.ror is not None:
        return left.ror == right.ror
    left_name, right_name = text_key(left.name), text_key(right.name)
    return bool(left_name) and left_name == right_name


def _merge_org_ref(known: OrgRef, other: OrgRef) -> OrgRef:
    return OrgRef(
        name=known.name or other.name,
        ror=known.ror or other.ror,
        country=known.country or other.country,
    )


def _merge_affiliations(target: list[OrgRef], extra: Sequence[OrgRef]) -> list[OrgRef]:
    merged = list(target)
    for org in extra:
        for index, known in enumerate(merged):
            if _same_org_ref(known, org):
                merged[index] = _merge_org_ref(known, org)
                break
        else:
            merged.append(org)
    return merged


def _same_person_ref(left: PersonRef, right: PersonRef) -> bool:
    if left.orcid is not None and right.orcid is not None:
        return left.orcid == right.orcid
    left_name, right_name = text_key(left.name), text_key(right.name)
    return bool(left_name) and left_name == right_name


def _merge_person_ref(known: PersonRef, other: PersonRef) -> PersonRef:
    orcid = known.orcid or other.orcid
    if known.orcid is not None:
        orcid_pending = known.orcid_pending
        orcid_sources = list(known.orcid_sources)
    else:
        orcid_pending = other.orcid_pending
        orcid_sources = list(other.orcid_sources)
    return PersonRef(
        name=known.name or other.name,
        given=known.given or other.given,
        family=known.family or other.family,
        orcid=orcid,
        orcid_pending=orcid_pending,
        affiliations=_merge_affiliations(known.affiliations, other.affiliations),
        orcid_sources=orcid_sources,
    )


def fuse_investigators(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[PersonRef] | None, FieldProvenance | None]:
    """Merge investigators, folding name-only entries into ORCID-bearing ones."""
    ordered = sorted(
        records, key=lambda record: policy.rank(EntityKind.PROJECT, name, record.source)
    )
    merged: list[PersonRef] = []
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in ordered:
        items = _project_facts(record).investigators or []
        if not items:
            continue
        dumped = [dump(item) for item in items]
        if record.source in values:
            for entry in dumped:
                if entry not in values[record.source]:
                    values[record.source].append(entry)
        else:
            values[record.source] = dumped
        added = False
        for item in items:
            for index, known in enumerate(merged):
                if _same_person_ref(known, item):
                    merged[index] = _merge_person_ref(known, item)
                    break
            else:
                merged.append(item.model_copy(deep=True))
                added = True
        if added or record.source not in contributors:
            contributors.append(record.source)
    if not merged:
        return None, None
    return merged, FieldProvenance(
        strategy=Strategy.UNION, chosen=list(dict.fromkeys(contributors)), values=values
    )


def fuse_participants(
    records: Sequence[SourceRecord], policy: FusionPolicy, name: str
) -> tuple[list[OrgRef] | None, FieldProvenance | None]:
    """Merge participants, folding name-only entries into ROR-bearing ones."""
    ordered = sorted(
        records, key=lambda record: policy.rank(EntityKind.PROJECT, name, record.source)
    )
    merged: list[OrgRef] = []
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in ordered:
        items = _project_facts(record).participants or []
        if not items:
            continue
        dumped = [dump(item) for item in items]
        if record.source in values:
            for entry in dumped:
                if entry not in values[record.source]:
                    values[record.source].append(entry)
        else:
            values[record.source] = dumped
        added = False
        for item in items:
            for index, known in enumerate(merged):
                if _same_org_ref(known, item):
                    merged[index] = _merge_org_ref(known, item)
                    break
            else:
                merged.append(item)
                added = True
        if added or record.source not in contributors:
            contributors.append(record.source)
    if not merged:
        return None, None
    return merged, FieldProvenance(
        strategy=Strategy.UNION, chosen=list(dict.fromkeys(contributors)), values=values
    )


class ProjectCore(BaseModel):
    """Fields that fusion chooses or merges across sources; every field is optional."""

    title: Annotated[str | None, authority(compare_text)] = None
    acronym: Annotated[str | None, authority(compare_labels)] = None
    code: Annotated[str | None, authority(compare_labels)] = None
    """The award code as the source writes it."""
    funder: Annotated[OrgRef | None, authority(compare_orgs)] = None
    programme: Annotated[str | None, authority(compare_labels)] = None
    """The funding stream or call, such as ``H2020-MSCA-IF-2019``."""
    start: Annotated[PartialDate | None, authority(compare_dates)] = None
    end: Annotated[PartialDate | None, authority(compare_dates)] = None
    amount: Annotated[Amount | None, authority(compare_amounts)] = None
    """The awarded sum as the source states it; sources differ on totals and per-year sums."""
    amount_usd: Annotated[Amount | None, authority(compare_amounts)] = None
    """The awarded sum converted to US dollars, when the source converts it."""
    topics: Annotated[list[Topic] | None, union(topic_key)] = None
    investigators: Annotated[
        list[PersonRef] | None, custom(Strategy.UNION, fuse_investigators)
    ] = None
    participants: Annotated[
        list[OrgRef] | None, custom(Strategy.UNION, fuse_participants)
    ] = None
    abstract: Annotated[str | None, authority(compare_never)] = None
    keywords: Annotated[list[str] | None, union(text_key)] = None
    url: Annotated[str | None, authority(compare_urls)] = None


class ProjectFacts(ProjectCore, Facts):
    """What one source record says about a project."""

    KIND: ClassVar[EntityKind] = EntityKind.PROJECT
    kind: Literal[EntityKind.PROJECT] = EntityKind.PROJECT
    metrics: ProjectMetrics | None = None


class Project(ProjectCore, Canonical):
    """A canonical project fused from one or more source records."""

    KIND: ClassVar[EntityKind] = EntityKind.PROJECT
    SCHEMES: ClassVar[tuple[str, ...]] = (
        "award",
        "doi",
        "raid",
        "openaire",
        "openalex",
        "gtr",
    )
    UNIQUE: ClassVar[frozenset[str]] = frozenset({"award"})
    kind: Literal[EntityKind.PROJECT] = EntityKind.PROJECT
    metrics: dict[str, ProjectMetrics] = {}
    """Per-source counts, keyed by source."""


__all__ = [
    "FUNDERS",
    "Funder",
    "Project",
    "ProjectCore",
    "ProjectFacts",
    "ProjectMetrics",
    "award_code",
    "award_pid",
    "funder_code",
]
