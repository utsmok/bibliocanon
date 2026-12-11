"""Fuse the records of one cluster into a canonical entity of its kind.

Each fused field declares a :class:`~bibliocanon.rules.Rule` in its type's
``Annotated`` metadata. ``authority`` takes the value of the best-ranked
source that has one, ``union`` merges every source's items, ``any_true`` is
true when any source says so, and a field may name its own ``fuser``. Every
fused field gets a :class:`~bibliocanon.model.FieldProvenance` entry with
each source's own value, a conflict level, and the dissenting sources. A
``metrics`` field is kept per source and never fused.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from functools import cache
from typing import Any

from pydantic import BaseModel

from .identity import Cluster, cluster
from .model import (
    Canonical,
    ConflictLevel,
    EntityKind,
    Facts,
    FieldProvenance,
    Strategy,
    dump,
)
from .organization import Organization
from .person import Person
from .project import Project
from .record import KINDS, AnyEntity, SourceRecord
from .rules import FusionPolicy, Rule
from .venue import Venue
from .work import Work


@cache
def rules_of(facts: type[Facts]) -> dict[str, Rule]:
    """Return the rule of every fused field of ``facts``, in field order.

    Raises:
        TypeError: a field other than ``kind`` or ``metrics`` has no rule.
    """
    rules: dict[str, Rule] = {}
    for name, info in facts.model_fields.items():
        if name in {"kind", "metrics"}:
            continue
        rule = next((item for item in info.metadata if isinstance(item, Rule)), None)
        if rule is None:
            raise TypeError(f"{facts.__name__}.{name} has no fusion rule")
        rules[name] = rule
    return rules


def _sorted(
    records: Sequence[SourceRecord], policy: FusionPolicy, kind: EntityKind, name: str
) -> list[SourceRecord]:
    return sorted(records, key=lambda record: policy.rank(kind, name, record.source))


class RuleInfo(BaseModel):
    """How one fused field is chosen, in plain words."""

    field: str
    strategy: Strategy
    comparator: str | None
    """Name of the function that classifies how far the sources' values differ."""
    comparator_doc: str | None
    """First line of the comparator's docstring."""
    order: list[str]
    """Source order the field uses."""
    follows: str | None
    """Field whose winning record donates the value, when the field follows another."""
    custom: bool
    """Whether the field fuses with its own function."""
    description: str
    """One sentence on how the value is chosen."""


def _describe(field: str, rule: Rule, order: list[str]) -> str:
    if rule.fuser is not None:
        return f"Fuses the {field} field with its own fusion function."
    if rule.follows is not None:
        return f"Takes the value of the {rule.follows} field of the record that won it."
    if rule.strategy is Strategy.AUTHORITY:
        if order:
            return (
                "Takes the value of the first source in the order "
                f"{', '.join(order)} that has one."
            )
        return "Takes the value of the first source that has one."
    if rule.strategy is Strategy.UNION:
        if order:
            return (
                f"Merges the items of every source in the order {', '.join(order)}, "
                "keeping the first occurrence of each."
            )
        return "Merges the items of every source, keeping the first occurrence of each."
    return "Reports true when at least one source reports the field as true."


def _explain(
    kind: EntityKind, field: str, rule: Rule, policy: FusionPolicy
) -> RuleInfo:
    comparator: str | None = None
    comparator_doc: str | None = None
    if rule.compare is not None:
        name = getattr(rule.compare, "__name__", None)
        if isinstance(name, str):
            comparator = name
        doc = getattr(rule.compare, "__doc__", None)
        if isinstance(doc, str):
            comparator_doc = doc.splitlines()[0].strip()
    return RuleInfo(
        field=field,
        strategy=rule.strategy,
        comparator=comparator,
        comparator_doc=comparator_doc,
        order=list(policy.order(kind, field)),
        follows=rule.follows,
        custom=rule.fuser is not None,
        description=_describe(field, rule, list(policy.order(kind, field))),
    )


def explain(
    kind: EntityKind, field: str, policy: FusionPolicy | None = None
) -> RuleInfo:
    """Explain how the fusion of ``field`` of ``kind`` picks its value.

    Raises:
        ValueError: the field has no fusion rule.
    """
    rules = rules_of(KINDS[kind].facts)
    if field not in rules:
        raise ValueError(f"{kind}.{field} has no fusion rule")
    return _explain(kind, field, rules[field], policy or FusionPolicy())


def explain_all(kind: EntityKind, policy: FusionPolicy | None = None) -> list[RuleInfo]:
    """Explain every fused field of ``kind``, in field order."""
    rules = rules_of(KINDS[kind].facts)
    policy = policy or FusionPolicy()
    return [_explain(kind, field, rule, policy) for field, rule in rules.items()]


def _authority(
    rule: Rule,
    kind: EntityKind,
    name: str,
    records: Sequence[SourceRecord],
    policy: FusionPolicy,
) -> tuple[Any, SourceRecord | None, FieldProvenance | None]:
    candidates = [
        (record, getattr(record.facts, name))
        for record in _sorted(records, policy, kind, name)
        if getattr(record.facts, name) is not None
    ]
    if not candidates:
        return None, None, None
    chosen_record, chosen = candidates[0]
    per_source: dict[str, Any] = {}
    for record, value in candidates:
        per_source.setdefault(record.source, value)
    compare = rule.compare
    compared = list(per_source.values())
    conflict = ConflictLevel.NONE
    dissent: list[str] = []
    if compare is not None and len(compared) > 1:
        conflict = compare(compared)
        if conflict is not ConflictLevel.NONE:
            dissent = [
                source
                for source, value in per_source.items()
                if source != chosen_record.source
                and compare([chosen, value]) is not ConflictLevel.NONE
            ]
    return (
        chosen,
        chosen_record,
        FieldProvenance(
            strategy=Strategy.AUTHORITY,
            chosen=[chosen_record.source],
            values={source: dump(value) for source, value in per_source.items()},
            conflict=conflict,
            dissent=dissent,
        ),
    )


def _sourced(item: Any, source: str) -> Any:
    """``item`` with ``source`` in its ``sources`` field, when it has one."""
    if isinstance(item, BaseModel) and "sources" in type(item).model_fields:
        sources: list[str] = item.__dict__["sources"]
        if source not in sources:
            return item.model_copy(update={"sources": [*sources, source]})
    return item


def _merge_item(kept: Any, item: Any, source: str) -> Any:
    """Fill the empty fields of ``kept`` from ``item``, an item with the same key.

    Only models with a ``sources`` field merge: the first-ranked source's
    values stay, a later source adds what the first one left out, and the
    later source joins ``sources``.
    """
    if not isinstance(kept, BaseModel) or "sources" not in type(kept).model_fields:
        return kept
    update: dict[str, Any] = {}
    for field in type(kept).model_fields:
        if field == "sources":
            continue
        current, other = getattr(kept, field), getattr(item, field)
        if (current is None or current == []) and other not in (None, []):
            update[field] = other
    merged = kept.model_copy(update=update) if update else kept
    return _sourced(merged, source)


def _union(
    rule: Rule,
    kind: EntityKind,
    name: str,
    records: Sequence[SourceRecord],
    policy: FusionPolicy,
) -> tuple[list[Any] | None, FieldProvenance | None]:
    key = rule.key or (lambda item: item)
    merged: dict[Any, Any] = {}
    values: dict[str, Any] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, kind, name):
        items = getattr(record.facts, name)
        if not items:
            continue
        values.setdefault(record.source, dump(items))
        added = False
        for item in items:
            item_key = key(item)
            if item_key not in merged:
                merged[item_key] = _sourced(item, record.source)
                added = True
            else:
                merged[item_key] = _merge_item(merged[item_key], item, record.source)
        if added or record.source not in contributors:
            contributors.append(record.source)
    if not merged:
        return None, None
    return list(merged.values()), FieldProvenance(
        strategy=Strategy.UNION, chosen=list(dict.fromkeys(contributors)), values=values
    )


def _any_true(
    name: str, records: Sequence[SourceRecord]
) -> tuple[bool | None, FieldProvenance | None]:
    values: dict[str, bool] = {}
    for record in records:
        value = getattr(record.facts, name)
        if value is not None:
            values[record.source] = values.get(record.source, False) or value
    if not values:
        return None, None
    result = any(values.values())
    differs = len(set(values.values())) > 1
    return result, FieldProvenance(
        strategy=Strategy.ANY_TRUE,
        chosen=[source for source, value in values.items() if value == result],
        values=dict(values),
        conflict=ConflictLevel.CONFLICT if differs else ConflictLevel.NONE,
        dissent=[source for source, value in values.items() if value != result],
    )


def fuse_cluster(group: Cluster, policy: FusionPolicy | None = None) -> AnyEntity:
    """Fuse the records of one cluster into the canonical model of its kind."""
    policy = policy or FusionPolicy()
    spec = KINDS[group.kind]
    records = group.records
    fused: dict[str, Any] = {}
    provenance: dict[str, FieldProvenance] = {}
    winners: dict[str, SourceRecord] = {}
    rules = rules_of(spec.facts)
    for name, rule in rules.items():
        if rule.follows is not None:
            continue
        if rule.fuser is not None:
            value, entry = rule.fuser(records, policy, name)
        elif rule.strategy is Strategy.AUTHORITY:
            value, winner, entry = _authority(rule, group.kind, name, records, policy)
            if winner is not None:
                winners[name] = winner
        elif rule.strategy is Strategy.UNION:
            value, entry = _union(rule, group.kind, name, records, policy)
        else:
            value, entry = _any_true(name, records)
        if entry is not None:
            fused[name] = value
            provenance[name] = entry
    for name, rule in rules.items():
        if rule.follows is not None and rule.follows in winners:
            fused[name] = getattr(winners[rule.follows].facts, name)
    record_ids: dict[str, list[str]] = {}
    metrics: dict[str, Any] = {}
    for record in records:
        record_ids.setdefault(record.source, []).append(record.record_id)
        record_metrics = getattr(record.facts, "metrics", None)
        if record_metrics is not None:
            metrics.setdefault(record.source, record_metrics)
    if "metrics" in spec.canonical.model_fields:
        fused["metrics"] = metrics
    entity = spec.canonical(
        canonical_id=group.canonical_id,
        identifiers=group.identifiers,
        links=group.links,
        records=record_ids,
        provenance=provenance,
        identity_conflicts=group.identity_conflicts,
        possible_duplicates=group.possible_duplicates,
        **fused,
    )
    return _typed(entity)


def _typed(entity: Canonical) -> AnyEntity:

    if isinstance(entity, Work | Person | Organization | Venue | Project):
        return entity
    raise TypeError(f"no canonical model for {type(entity).__name__}")


def fuse(
    records: Iterable[SourceRecord], policy: FusionPolicy | None = None
) -> list[AnyEntity]:
    """Cluster ``records`` and fuse every cluster."""
    return [fuse_cluster(group, policy) for group in cluster(records)]


__all__ = ["RuleInfo", "explain", "explain_all", "fuse", "fuse_cluster", "rules_of"]
