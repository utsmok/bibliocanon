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
                merged[item_key] = item
                added = True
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


__all__ = ["fuse", "fuse_cluster", "rules_of"]
