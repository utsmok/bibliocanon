"""Find where sources disagree about the same entity, and how often.

:func:`discrepancies` lists every field on which the sources of a fused
entity disagree, every refused merge (two ORCIDs, two ROR ids), and every
possible duplicate, with each source's value and where to report a fix.
:func:`agreement` counts, for each pair of sources and each field, how often
their values agree across many entities; a low rate points at a field that
one source maps or curates differently.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable
from functools import cache
from itertools import combinations
from typing import Any

from pydantic import BaseModel, TypeAdapter

from .curation import Dismissal, dismissed_by
from .fusion import rules_of
from .model import Canonical, ConflictLevel, EntityKind, Strategy, dump
from .record import KINDS


class Correction(BaseModel):
    """Who can fix a value at a source, and where to ask."""

    who: str
    url: str | None = None


CORRECTIONS: dict[str, Correction] = {
    "openalex": Correction(
        who="OpenAlex support, with the record id, the field, the right value, and an evidence URL",
        url="https://help.openalex.org/access/fixing-errors/works",
    ),
    "crossref": Correction(
        who="the publisher or funder that deposited the record, by redepositing it",
        url="https://www.crossref.org/documentation/register-maintain-records/maintaining-your-metadata/updating-your-metadata",
    ),
    "datacite": Correction(who="the repository or data centre that registered the DOI"),
    "ror": Correction(who="ROR curation", url="https://curation-request.ror.org/"),
    "orcid": Correction(who="the person who holds the ORCID record"),
    "openaire": Correction(
        who="the data source that OpenAIRE aggregates; organizations through OpenOrgs",
        url="https://openorgs.openaire.eu/what-is-openorgs",
    ),
    "oai": Correction(who="the repository's manager"),
    "wikidata": Correction(who="any Wikidata editor", url="https://www.wikidata.org/"),
}
"""Where each source takes corrections, from the sources' own documentation."""


class Discrepancy(BaseModel):
    """One disagreement about one entity."""

    kind: EntityKind
    canonical_id: str
    field: str
    """A field name, ``identity.<scheme>`` for a refused merge, or ``possible_duplicate``."""
    level: ConflictLevel
    chosen: list[str]
    """Sources whose value the canonical entity uses."""
    chosen_value: Any = None
    values: dict[str, Any] = {}
    """Each source's own value, JSON-serialized."""
    dissent: list[str] = []
    """Sources whose value differs from the chosen one."""
    fix_at: dict[str, Correction] = {}
    """For each dissenting source with a known channel, where to report the fix."""


def _corrections(sources: Iterable[str]) -> dict[str, Correction]:
    return {source: CORRECTIONS[source] for source in sources if source in CORRECTIONS}


def _entity_discrepancies(
    entity: Canonical, *, include_minor: bool, fields: set[str] | None
) -> list[Discrepancy]:
    kind = entity.KIND
    found: list[Discrepancy] = []
    for name, entry in entity.conflicts(include_minor=include_minor).items():
        if fields is not None and name not in fields:
            continue
        # A union field's canonical value is the merged list, not one
        # source's contribution; the fused field carries it.
        chosen_value = entry.values.get(entry.chosen[0]) if entry.chosen else None
        fused_value = getattr(entity, name, None)
        if fused_value is not None:
            chosen_value = dump(fused_value)
        found.append(
            Discrepancy(
                kind=kind,
                canonical_id=entity.canonical_id,
                field=name,
                level=entry.conflict,
                chosen=entry.chosen,
                chosen_value=chosen_value,
                values=entry.values,
                dissent=entry.dissent,
                fix_at=_corrections(entry.dissent),
            )
        )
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


__all__ = [
    "CORRECTIONS",
    "Agreement",
    "Correction",
    "Discrepancy",
    "agreement",
    "discrepancies",
    "to_csv",
    "to_markdown",
]
