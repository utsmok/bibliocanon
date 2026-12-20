"""Find where sources disagree about the same entity, and how often.

:func:`discrepancies` lists every field on which the sources of a fused
entity disagree, every refused merge (two ORCIDs, two ROR ids), every
possible duplicate, and every cross-field contradiction such as a venue
whose ``has_apc`` is false while a source lists an APC price, with each
source's value and where to report a fix.
:func:`agreement` counts, for each pair of sources and each field, how often
their values agree across many entities; a low rate points at a field that
one source maps or curates differently.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import cache
from itertools import combinations
from typing import Any, Literal

from pydantic import BaseModel, TypeAdapter

from .curation import Dismissal, dismissed_by
from .fusion import rules_of
from .model import Canonical, ConflictLevel, EntityKind, Strategy, dump
from .record import KINDS
from .rules import SOURCE_NAMES
from .venue import Venue

CorrectionFormat = Literal["text", "ror-issue", "wikidata", "openalex"]
"""The payload shape :func:`correction_payload` renders for one channel."""


class Correction(BaseModel):
    """Who can fix a value at a source, and where to ask."""

    who: str
    url: str | None = None
    format: CorrectionFormat = "text"
    """The payload shape the channel takes."""


CORRECTIONS: dict[str, Correction] = {
    "openalex": Correction(
        who="OpenAlex support, with the record id, the field, the right value, and an evidence URL",
        url="https://help.openalex.org/access/fixing-errors/works",
        format="openalex",
    ),
    "crossref": Correction(
        who="the publisher or funder that deposited the record, by redepositing it",
        url="https://www.crossref.org/documentation/register-maintain-records/maintaining-your-metadata/updating-your-metadata",
    ),
    "datacite": Correction(who="the repository or data centre that registered the DOI"),
    "ror": Correction(
        who="ROR curation",
        url="https://curation-request.ror.org/",
        format="ror-issue",
    ),
    "orcid": Correction(who="the person who holds the ORCID record"),
    "openaire": Correction(
        who="the data source that OpenAIRE aggregates; organizations through OpenOrgs",
        url="https://openorgs.openaire.eu/what-is-openorgs",
    ),
    "oai": Correction(who="the repository's manager"),
    "wikidata": Correction(
        who="any Wikidata editor", url="https://www.wikidata.org/", format="wikidata"
    ),
    # https://europepmc.org/ContactUs names the help desk for website and data feedback.
    "europepmc": Correction(
        who="the Europe PMC help desk (helpdesk@europepmc.org)",
        url="https://europepmc.org/ContactUs",
    ),
    # The feedback page lists the OpenCitations contact addresses
    # (contact@opencitations.net, tech@opencitations.net).
    "opencitations": Correction(
        who="OpenCitations through the feedback page, or contact@opencitations.net",
        url="https://opencitations.net/feedback-page/",
    ),
    # portal.issn.org/faq6 is the portal's "Modification requests" FAQ.
    "issn": Correction(
        who="the ISSN centre, through the portal's modification request",
        url="https://portal.issn.org/faq6",
    ),
    # https://doaj.org/contact routes metadata feedback to the help desk.
    "doaj": Correction(
        who="the DOAJ help desk (helpdesk@doaj.org)",
        url="https://doaj.org/contact",
    ),
    # The TSV page "Propose a change to the Publication Forum" says
    # corrections to a channel's information go through the JUFO portal
    # after logging in.
    "jufo": Correction(
        who="the Publication Forum, through a change proposal in the JUFO portal (login required)",
        url="https://tsv.fi/en/assessment-and-openness/assessment-of-publication-channels/publication-forum/propose-a-change-to-the-publication-forum",
    ),
    # report.nih.gov/contactus ("Need Help?") asks for a Corrections subject
    # line (Corrections - Project Abstract or Title, ...) and carries the
    # mailto link to report@mail.nih.gov.
    "nihreporter": Correction(
        who="the NIH RePORT support team by email (report@mail.nih.gov), with a Corrections subject line",
        url="https://report.nih.gov/contactus",
    ),
    "ukrigtr": Correction(
        who="the Gateway to Research help desk (support@funding-service.ukri.org)",
        url="https://gtr.ukri.org/contact-us",
    ),
    # The Research.gov FAQ answers "What should I do if I see incorrect data
    # for an award record?" with "contact Research.gov" (rgov@nsf.gov).
    "nsfawards": Correction(
        who="the Research.gov team (rgov@nsf.gov)",
        url="https://resources.research.gov/common/robohelp/public/WebHelp/Frequently_Asked_Questions.htm",
    ),
    "retraction_watch": Correction(
        who="Retraction Watch, via its corrections contact",
        url="https://retractionwatch.com/",
    ),
}
"""Where each source takes corrections, from the sources' own documentation."""


class Discrepancy(BaseModel):
    """One disagreement about one entity."""

    kind: EntityKind
    canonical_id: str
    field: str
    """A field name, ``identity.<scheme>`` for a refused merge,
    ``has_apc.apc_prices`` for the venue APC contradiction, or
    ``possible_duplicate``."""
    level: ConflictLevel
    chosen: list[str]
    """Sources whose value the canonical entity uses."""
    chosen_value: Any = None
    values: dict[str, Any] = {}
    """Each source's own value, JSON-serialized."""
    dissent: list[str] = []
    """Sources whose value differs from the chosen one, or fails the field's check."""
    rejected: dict[str, str] = {}
    """Sources whose value fails the field's check, with the reason: such a
    value is wrong whatever the other sources say."""
    fix_at: dict[str, Correction] = {}
    """For each dissenting source with a known channel, where to report the fix."""


def _corrections(sources: Iterable[str]) -> dict[str, Correction]:
    return {source: CORRECTIONS[source] for source in sources if source in CORRECTIONS}


APC_CROSS_FIELD = "has_apc.apc_prices"
"""The field name of the venue contradiction: ``has_apc`` false beside a listed APC price."""


def _apc_cross_field(entity: Venue) -> Discrepancy | None:
    """The venue whose fused ``has_apc`` is false while a source lists prices.

    One source states ``has_apc`` (DOAJ), another lists ``apc_prices``
    (OpenAlex); when fusion takes the false flag, the listed price
    contradicts it and one of the two claims is wrong. Reported as one
    discrepancy that names both fields, so a curator checks both.
    """
    # A 0.0 price says "no APC" too, so only a positive price contradicts.
    if entity.has_apc is not False or not any(
        p.value > 0 for p in entity.apc_prices or ()
    ):
        return None
    has_apc = entity.provenance.get("has_apc")
    prices = entity.provenance.get("apc_prices")
    values: dict[str, Any] = dict(has_apc.values) if has_apc else {}
    for source, listed in (prices.values if prices else {}).items():
        values.setdefault(source, listed)
    chosen = has_apc.chosen if has_apc else []
    dissent = [s for s in (prices.chosen if prices else []) if s not in chosen]
    return Discrepancy(
        kind=EntityKind.VENUE,
        canonical_id=entity.canonical_id,
        field=APC_CROSS_FIELD,
        level=ConflictLevel.CONFLICT,
        chosen=list(chosen),
        chosen_value=entity.has_apc,
        values=values,
        dissent=dissent,
        fix_at=_corrections(dissent),
    )


def _entity_discrepancies(
    entity: Canonical, *, include_minor: bool, fields: set[str] | None
) -> list[Discrepancy]:
    kind = entity.KIND
    found: list[Discrepancy] = []
    listed = entity.conflicts(include_minor=include_minor)
    for name, entry in entity.provenance.items():
        if name not in listed and not entry.rejected:
            continue
        if fields is not None and name not in fields:
            continue
        # A union field's canonical value is the merged list, not one
        # source's contribution; the fused field carries it.
        chosen_value = entry.values.get(entry.chosen[0]) if entry.chosen else None
        fused_value = getattr(entity, name, None)
        if fused_value is not None:
            chosen_value = dump(fused_value)
        # A rejected value is always wrong, so it lists at conflict level.
        level = ConflictLevel.CONFLICT if entry.rejected else entry.conflict
        dissent = [*entry.dissent, *entry.rejected]
        found.append(
            Discrepancy(
                kind=kind,
                canonical_id=entity.canonical_id,
                field=name,
                level=level,
                chosen=entry.chosen,
                chosen_value=chosen_value,
                values={
                    **entry.values,
                    **{source: r.value for source, r in entry.rejected.items()},
                },
                dissent=dissent,
                rejected={source: r.reason for source, r in entry.rejected.items()},
                fix_at=_corrections(dissent),
            )
        )
    if isinstance(entity, Venue) and (fields is None or APC_CROSS_FIELD in fields):
        item = _apc_cross_field(entity)
        if item is not None:
            found.append(item)
    for conflict in entity.identity_conflicts:
        name = f"identity.{conflict.scheme}"
        if fields is not None and name not in fields:
            continue
        sources = list(dict.fromkeys(key.split(":", 1)[0] for key in conflict.records))
        found.append(
            Discrepancy(
                kind=kind,
                canonical_id=entity.canonical_id,
                field=name,
                level=ConflictLevel.CONFLICT,
                chosen=[],
                chosen_value=conflict.values[0],
                values={"values": conflict.values, "records": conflict.records},
                dissent=sources,
                fix_at=_corrections(sources),
            )
        )
    if include_minor and (fields is None or "possible_duplicate" in fields):
        found.extend(
            Discrepancy(
                kind=kind,
                canonical_id=entity.canonical_id,
                field="possible_duplicate",
                level=ConflictLevel.MINOR,
                chosen=[],
                chosen_value=candidate.canonical_id,
                values={"rule": candidate.rule},
            )
            for candidate in entity.possible_duplicates
        )
    return found


def discrepancies(
    entities: Iterable[Canonical],
    *,
    include_minor: bool = False,
    fields: Iterable[str] | None = None,
    sources: Iterable[str] | None = None,
    dismissals: Iterable[Dismissal] = (),
) -> list[Discrepancy]:
    """List the disagreements in ``entities``.

    Args:
        entities: Fused entities of any kind.
        include_minor: Also list minor disagreements (explained differences,
            such as a print year one after the online year) and possible
            duplicates.
        fields: Only these fields (``title``, ``identity.orcid``, ...).
        sources: Only disagreements in which one of these sources dissents.
        dismissals: Disagreement classes a curator has dismissed; matching
            items are dropped (:func:`~bibliocanon.curation.dismissed_by`).
    """
    wanted_fields = set(fields) if fields is not None else None
    wanted_sources = set(sources) if sources is not None else None
    found = [
        item
        for entity in entities
        for item in _entity_discrepancies(
            entity, include_minor=include_minor, fields=wanted_fields
        )
    ]
    kept = [item for item in found if dismissed_by(item, dismissals) is None]
    if wanted_sources is None:
        return kept
    return [item for item in kept if wanted_sources & set(item.dissent)]


class Agreement(BaseModel):
    """How often two sources agree on one field of one entity kind."""

    kind: EntityKind
    field: str
    left: str
    right: str
    compared: int = 0
    """Entities on which both sources have a value."""
    agreed: int = 0
    minor: int = 0
    conflicted: int = 0

    @property
    def rate(self) -> float | None:
        """Share of compared entities on which the two values agree."""
        return self.agreed / self.compared if self.compared else None


_COMPARED = frozenset({Strategy.AUTHORITY, Strategy.ANY_TRUE})


@cache
def _adapter(kind: EntityKind, name: str) -> TypeAdapter[Any]:
    annotation = KINDS[kind].facts.model_fields[name].annotation
    return TypeAdapter(Any if annotation is None else annotation)


def agreement(entities: Iterable[Canonical]) -> list[Agreement]:
    """Count pairwise agreement of sources per kind and field.

    Only fields that take one source's value (``authority`` fields, and
    ``any_true`` flags) are compared; the field's own comparator decides
    whether two values agree, so a print year one after the online year
    counts as minor, not as a conflict.
    """
    table: dict[tuple[EntityKind, str, str, str], Agreement] = {}
    for entity in entities:
        kind = entity.KIND
        rules = rules_of(KINDS[kind].facts)
        for name, entry in entity.provenance.items():
            rule = rules.get(name)
            if rule is None or entry.strategy not in _COMPARED:
                continue
            adapter = _adapter(kind, name)
            typed = {
                source: adapter.validate_python(value)
                for source, value in entry.values.items()
            }
            for left, right in combinations(sorted(typed), 2):
                if rule.compare is not None:
                    level = rule.compare([typed[left], typed[right]])
                else:
                    level = (
                        ConflictLevel.NONE
                        if typed[left] == typed[right]
                        else ConflictLevel.CONFLICT
                    )
                row = table.setdefault(
                    (kind, name, left, right),
                    Agreement(kind=kind, field=name, left=left, right=right),
                )
                row.compared += 1
                if level is ConflictLevel.NONE:
                    row.agreed += 1
                elif level is ConflictLevel.MINOR:
                    row.minor += 1
                else:
                    row.conflicted += 1
    return sorted(
        table.values(), key=lambda row: (row.kind, row.field, row.left, row.right)
    )


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _rows(item: Discrepancy) -> list[tuple[str, str]]:
    """The report rows of one discrepancy: one per source value, or the payload.

    Refused merges and possible duplicates carry metadata, not per-source
    values, so they become one plain row instead of bogus ``values`` or
    ``rule`` sources.
    """
    if item.field == "possible_duplicate":
        rule = item.values.get("rule", "")
        text = f"possible duplicate of {item.chosen_value}"
        if rule:
            text += f" (rule {rule})"
        return [("", text)]
    if item.field.startswith("identity."):
        values = ", ".join(str(value) for value in item.values.get("values", []))
        records = ", ".join(str(record) for record in item.values.get("records", []))
        return [("", f"values {values}; records {records}")]
    return [(source, _cell(value)) for source, value in item.values.items()]


def to_csv(items: Iterable[Discrepancy]) -> str:
    """Return discrepancies as CSV, one row per source value."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "kind",
            "canonical_id",
            "field",
            "level",
            "source",
            "value",
            "chosen",
            "fix_at",
        ]
    )
    for item in items:
        for source, value in _rows(item):
            correction = item.fix_at.get(source)
            writer.writerow(
                [
                    item.kind,
                    item.canonical_id,
                    item.field,
                    item.level,
                    source,
                    value,
                    "yes" if source in item.chosen else "",
                    correction.url or correction.who if correction else "",
                ]
            )
    return buffer.getvalue()


def to_markdown(items: Iterable[Discrepancy]) -> str:
    """Return discrepancies as a Markdown report, one section per entity."""
    by_entity: dict[str, list[Discrepancy]] = {}
    for item in items:
        by_entity.setdefault(item.canonical_id, []).append(item)
    lines: list[str] = []
    for canonical_id, found in by_entity.items():
        lines += [f"## {canonical_id}", ""]
        for item in found:
            lines += [f"### {item.field} ({item.level})", ""]
            rows = _rows(item)
            plain = [text for source, text in rows if not source]
            for text in plain:
                lines += [text, ""]
            if len(rows) > len(plain):
                lines += ["|Source|Value|", "|---|---|"]
                for source, value in rows:
                    if not source:
                        continue
                    marker = " (chosen)" if source in item.chosen else ""
                    text = value.replace("|", "\\|").replace("\n", " ")
                    lines.append(f"|{source}{marker}|{text}|")
                lines.append("")
            for source, correction in item.fix_at.items():
                where = f" at {correction.url}" if correction.url else ""
                lines.append(f"- To fix {source}: ask {correction.who}{where}.")
            if item.fix_at:
                lines.append("")
    return "\n".join(lines)


_WIKIDATA_ITEMS: dict[str, str] = {
    "openalex": "Q107507571",
    "crossref": "Q5188229",
    "openaire": "Q109498259",
    "ror": "Q110235640",
    "datacite": "Q821542",
    "doaj": "Q1227538",
    "opencitations": "Q26382154",
    "europepmc": "Q5412157",
    "arxiv": "Q118398",
}
"""The Wikidata item of each source that has one, for ``stated in`` references."""

_FIELD_PROPERTIES: dict[tuple[EntityKind, str], str] = {
    (EntityKind.WORK, "title"): "P1476",
    (EntityKind.WORK, "doi"): "P356",
    (EntityKind.WORK, "publication_year"): "P577",
    (EntityKind.VENUE, "name"): "P1476",
    (EntityKind.VENUE, "abbreviated_name"): "P1813",
    (EntityKind.VENUE, "issn_l"): "P236",
    (EntityKind.VENUE, "issns"): "P236",
    (EntityKind.VENUE, "homepage"): "P856",
    (EntityKind.ORGANIZATION, "name"): "P1448",
    (EntityKind.ORGANIZATION, "acronyms"): "P1813",
    (EntityKind.ORGANIZATION, "website"): "P856",
    (EntityKind.ORGANIZATION, "established"): "P571",
    (EntityKind.ORGANIZATION, "city"): "P159",
    (EntityKind.ORGANIZATION, "country"): "P17",
}
"""The Wikidata property of each field QuickStatements can set."""

_ITEM_PROPERTIES = frozenset({"P17", "P159"})
"""Properties whose value must be a Wikidata item id, not a string."""

_QID = re.compile(r"^Q\d+$")


_FIELD_NAMES = {
    "apc": "the article processing charge (APC)",
    "has_apc": "whether the journal charges an APC",
    "has_apc.apc_prices": "whether the journal charges an APC",
    "in_doaj": "whether DOAJ lists the journal",
    "open_access": "whether the journal is fully open access",
}
"""Field names that read after "disagree on"; other fields get "the <field>"."""

_SCHEME_NAMES = {
    "issnl": "ISSN-L",
    "issn": "ISSN",
    "doi": "DOI",
    "ror": "ROR",
    "orcid": "ORCID",
    "openalex": "OpenAlex",
    "wikidata": "Wikidata",
}


def _display(value: Any) -> str:
    """One value the way a person reads it: 4,170 USD, yes, no."""
    if value is None:
        return "no value"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return "; ".join(_display(v) for v in value) or "no value"
    if isinstance(value, dict) and set(value) == {"value", "currency"}:
        amount = float(value["value"])
        number = f"{amount:,.0f}" if amount.is_integer() else f"{amount:,.2f}"
        return f"{number} {value['currency']}"
    return _cell(value)


def _source_names(sources: Iterable[str]) -> str:
    return " and ".join(SOURCE_NAMES.get(s, s) for s in sources) or "another source"


def _field_name(field: str) -> str:
    return (
        _FIELD_NAMES.get(field) or f"the {field.replace('_', ' ').replace('.', ', ')}"
    )


def _entity_ref(item: Discrepancy, entity: Canonical | None) -> str:
    """The entity as a person can look it up: its name and readable identifier."""
    body = item.canonical_id.removeprefix("urn:biblio:")
    _kind, _, rest = body.partition(":")
    scheme, sep, value = rest.partition(":")
    pid = (
        f"{_SCHEME_NAMES.get(scheme, scheme)} {value}"
        if sep and value
        else item.canonical_id
    )
    label = _entity_label(entity)
    return f"{label} ({pid})" if label else pid


def _urn_pid(canonical_id: str, scheme: str) -> str | None:
    """The ``scheme`` value inside ``urn:biblio:<kind>:<scheme>:<value>``."""
    body = canonical_id.removeprefix("urn:biblio:")
    if body == canonical_id:
        return None
    _kind, _, rest = body.partition(":")
    got_scheme, sep, value = rest.partition(":")
    if sep and got_scheme == scheme and value:
        return value
    return None


def _entity_pid(item: Discrepancy, entity: Canonical | None, scheme: str) -> str | None:
    if entity is not None and (value := entity.pid(scheme)):
        return value
    return _urn_pid(item.canonical_id, scheme)


def _entity_label(entity: Canonical | None) -> str | None:
    for name in ("title", "name"):
        if isinstance(value := getattr(entity, name, None), str) and value:
            return value
    return None


def _ror_issue_body(item: Discrepancy, entity: Canonical | None) -> str:
    """The body of a ``ror-community/ror-updates`` "Modify existing ROR record" issue."""
    if entity is None:
        msg = "the ror channel needs the fused entity; pass entity="
        raise ValueError(msg)
    label = getattr(entity, "name", None)
    ror = _entity_pid(item, entity, "ror")
    if not label:
        msg = f"the ror channel needs the name of {item.canonical_id}; the entity has none"
        raise ValueError(msg)
    if not ror:
        msg = f"the ror channel needs the ROR id of {item.canonical_id}; the entity has none"
        raise ValueError(msg)
    correct = _display(item.chosen_value)
    return (
        "Summary of request: Modify the information in an existing ROR record\n"
        "\n"
        f"Name of organization: {label}\n"
        f"ROR ID: https://ror.org/{ror}\n"
        "Which part of the record needs to be changed?\n"
        f"{_field_name(item.field)}\n"
        "\n"
        "Description of change:\n"
        f"Sources disagree on {_field_name(item.field)}. The ROR record says "
        f"{_display(item.values.get('ror'))}. According to "
        f"{_source_names(item.chosen)}, it is {correct}.\n"
    )


def _quickstatements(item: Discrepancy, entity: Canonical | None) -> str:
    """QuickStatements lines that set the canonical value with references."""
    qid = _entity_pid(item, entity, "wikidata")
    if qid is None:
        msg = (
            "the wikidata channel needs the entity's Wikidata id, which the "
            "discrepancy does not carry; pass entity="
        )
        raise ValueError(msg)
    prop = _FIELD_PROPERTIES.get((item.kind, item.field))
    if prop is None:
        msg = f"no Wikidata property is mapped for the {item.kind.value} field {item.field!r}"
        raise ValueError(msg)
    correct = item.chosen_value
    if correct is None:
        msg = f"the wikidata channel needs a canonical value for {item.canonical_id}"
        raise ValueError(msg)
    values = correct if isinstance(correct, list) else [correct]

    reference = []
    for source in item.chosen:
        if source_item := _WIKIDATA_ITEMS.get(source):
            reference = ["S248", source_item]
            break
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    reference += ["S813", f"+{today}T00:00:00Z/11"]

    lines = []
    wrong = item.values.get("wikidata")
    if (
        wrong is not None
        and isinstance(wrong, str)
        and (prop not in _ITEM_PROPERTIES or _QID.fullmatch(wrong))
    ):
        lines.append(f"-{qid}\t{prop}\t{_qs_value(prop, wrong)}")
    lines.extend(
        f"{qid}\t{prop}\t{_qs_value(prop, value)}\t" + "\t".join(reference)
        for value in values
    )
    return "\n".join(lines)


def _qs_value(prop: str, value: Any) -> str:
    """One value as the QuickStatements literal ``prop`` takes."""
    if isinstance(value, str) and _QID.fullmatch(value):
        return value
    if isinstance(value, str) and prop in _ITEM_PROPERTIES:
        msg = f"{prop} needs the Wikidata item id (Q...) of the value; got {value!r}"
        raise ValueError(msg)
    if isinstance(value, bool):
        raise ValueError(f"{prop} does not take boolean values in QuickStatements")
    if isinstance(value, int):
        # A bare year becomes an inception/publication date at year precision.
        return f"+{value}-01-01T00:00:00Z/9"
    if isinstance(value, str):
        escaped = (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\t", "\\t")
        )
        return f'"{escaped}"'
    msg = f"{prop} cannot take the value {value!r} in QuickStatements"
    raise ValueError(msg)


def _openalex_ticket(item: Discrepancy, entity: Canonical | None) -> str:
    """The four parts an OpenAlex ticket asks for: what, where, should, evidence."""
    openalex_id = _entity_pid(item, entity, "openalex")
    if openalex_id is not None:
        where = f"https://openalex.org/{openalex_id}"
    elif doi := _entity_pid(item, entity, "doi"):
        where = f"https://doi.org/{doi}"
    else:
        where = item.canonical_id
    if "openalex" in item.rejected:
        what = (
            f"OpenAlex gives {_display(item.values.get('openalex'))} as "
            f"{_field_name(item.field)}. {item.rejected['openalex']}"
        )
    else:
        others = "; ".join(
            f"{_source_names([source])} says {_display(value)}"
            for source, value in item.values.items()
            if source != "openalex"
        )
        what = (
            f"sources disagree on {_field_name(item.field)}. OpenAlex says "
            f"{_display(item.values.get('openalex'))}; {others}."
        )
    should = (
        f"{_display(item.chosen_value)}, according to {_source_names(item.chosen)}"
        if item.chosen
        else "no value until a source gives a valid one"
    )
    evidence = (
        f"see {_entity_ref(item, entity)} in {_source_names(item.chosen)}"
        if item.chosen
        else f"the OpenAlex record of {_entity_ref(item, entity)}"
    )
    return (
        f"What is wrong: {what}\n"
        f"Where: {where}\n"
        f"What it should be: {should}.\n"
        f"Evidence: {evidence}.\n"
    )


def _plain_text(
    item: Discrepancy, source: str, correction: Correction, entity: Canonical | None
) -> str:
    where = f" Ask {correction.who}: {correction.url}." if correction.url else ""
    if source in item.rejected:
        other = (
            f" {_source_names(item.chosen)} gives {_display(item.chosen_value)}."
            if item.chosen
            else ""
        )
        return (
            f"{_source_names([source])} gives {_display(item.values.get(source))} as "
            f"{_field_name(item.field)} for {_entity_ref(item, entity)}. "
            f"{item.rejected[source]}{other}{where}"
        )
    return (
        f"Sources disagree on {_field_name(item.field)} for "
        f"{_entity_ref(item, entity)}. {_source_names([source])} says "
        f"{_display(item.values.get(source))}. According to "
        f"{_source_names(item.chosen)}, it is {_display(item.chosen_value)}.{where}"
    )


def correction_payload(
    item: Discrepancy, entity: Canonical | None = None
) -> dict[str, str]:
    """Render one discrepancy as the payload of each channel it names.

    One entry per dissenting source with a known channel, in the shape
    that channel takes: a ``ror-community/ror-updates`` issue body for
    ``ror``, QuickStatements lines (with ``stated in`` references) for
    ``wikidata``, the four-part OpenAlex ticket draft (what is wrong,
    where, what it should be, evidence) for ``openalex``, and a plain
    human-readable paragraph for every other channel. Rendering only:
    nothing is posted anywhere.

    Args:
        item: One discrepancy from :func:`discrepancies`.
        entity: The fused entity the discrepancy came from, for the
            channels that need identifiers the discrepancy does not
            carry (the ROR id and name, the Wikidata item id, the
            OpenAlex record id).

    Raises:
        ValueError: A channel needs data the arguments do not carry (see
            the channel helpers above).
    """
    payloads: dict[str, str] = {}
    for source, correction in item.fix_at.items():
        if correction.format == "ror-issue":
            payloads[source] = _ror_issue_body(item, entity)
        elif correction.format == "wikidata":
            payloads[source] = _quickstatements(item, entity)
        elif correction.format == "openalex":
            payloads[source] = _openalex_ticket(item, entity)
        else:
            payloads[source] = _plain_text(item, source, correction, entity)
    return payloads


__all__ = [
    "APC_CROSS_FIELD",
    "CORRECTIONS",
    "Agreement",
    "Correction",
    "CorrectionFormat",
    "Discrepancy",
    "agreement",
    "correction_payload",
    "discrepancies",
    "to_csv",
    "to_markdown",
]
