"""Fuse the records of one cluster into a canonical entity of its kind.

Each fused field declares a :class:`~bibliocanon.rules.Rule` in its type's
``Annotated`` metadata. ``authority`` takes the value of the best-ranked
source that has one, ``union`` merges every source's items, ``any_true`` is
true when any source says so, and a field may name its own ``fuser``. Every
fused field gets a :class:`~bibliocanon.model.FieldProvenance` entry with
each source's own value, a conflict level, and the dissenting sources. A
``metrics`` field is kept per source and never fused.

One source may contribute several records to a cluster (split OpenAlex
profiles, a funder and an institution record). Up to three of them merge,
their non-empty metrics and values combining; beyond that, only the first
record of the source donates values and a
:class:`~bibliocanon.model.CardinalityWarning` reports the split. Sources the
policy bars from canonical values (:attr:`FusionPolicy.comparison_only`,
:attr:`FusionPolicy.allowed_licenses`) never donate values but keep their
place in provenance and comparisons.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from functools import cache
from typing import Any

from pydantic import BaseModel, TypeAdapter

from .identity import Cluster, cluster
from .model import (
    Canonical,
    CardinalityWarning,
    ConflictLevel,
    EntityKind,
    Facts,
    FieldProvenance,
    Rejected,
    Strategy,
    dump,
)
from .organization import Organization
from .person import Person
from .project import Project
from .record import KINDS, AnyEntity, SourceRecord
from .rules import FusionPolicy, Rule, display_name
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
        return (
            f"Takes the value of the {field} field of the record that won "
            f"the {rule.follows} field."
        )
    if rule.strategy is Strategy.AUTHORITY:
        if order:
            return (
                "Takes the value of the first source in the order "
                f"{', '.join(display_name(source) for source in order)} "
                "that has one."
            )
        return "Takes the value of the first source that has one."
    if rule.strategy is Strategy.UNION:
        if order:
            return (
                "Merges the items of every source in the order "
                f"{', '.join(display_name(source) for source in order)}, "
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
    candidates: list[tuple[SourceRecord, Any]] = []
    rejected: dict[str, Rejected] = {}
    for record in _sorted(records, policy, kind, name):
        value = getattr(record.facts, name)
        if value is None:
            continue
        reason = rule.check(value) if rule.check is not None else None
        if reason is None:
            candidates.append((record, value))
        else:
            rejected.setdefault(
                record.source, Rejected(value=dump(value), reason=reason)
            )
    if not candidates:
        if not rejected:
            return None, None, None
        return (
            None,
            None,
            FieldProvenance(
                strategy=Strategy.AUTHORITY, chosen=[], values={}, rejected=rejected
            ),
        )
    chosen_record, chosen = candidates[0]
    per_source: dict[str, Any] = {}
    for record, value in candidates:
        per_source.setdefault(record.source, value)
    # A source with one usable record is not reported for a second, bad one.
    rejected = {s: r for s, r in rejected.items() if s not in per_source}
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
            rejected=rejected,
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
    seen_keys: dict[str, set[Any]] = {}
    contributors: list[str] = []
    for record in _sorted(records, policy, kind, name):
        items = getattr(record.facts, name)
        if not items:
            continue
        dumped = [dump(item) for item in items]
        if record.source in values:
            # Several records of one source merge their values too; a
            # setdefault here would silently drop the later records' items.
            seen = seen_keys[record.source]
            for item, item_dump in zip(items, dumped, strict=True):
                item_key = key(item)
                if item_key in seen:
                    continue
                seen.add(item_key)
                values[record.source].append(item_dump)
        else:
            values[record.source] = dumped
            seen_keys[record.source] = {key(item) for item in items}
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


MAX_SAME_SOURCE_RECORDS = 3
"""Same-source records in one cluster that still merge; beyond that, only the
first record of the source donates values."""


@cache
def _validator(kind: EntityKind, name: str) -> TypeAdapter[Any]:
    annotation = KINDS[kind].facts.model_fields[name].annotation
    return TypeAdapter(Any if annotation is None else annotation)


def _trimmed(records: Sequence[SourceRecord]) -> list[SourceRecord]:
    """The records that donate values, with a large same-source split cut.

    Up to three records of one source merge; beyond that, only the first
    record of the source donates values, and the split is reported as a
    cardinality warning on the fused entity.
    """
    totals: dict[str, int] = {}
    for record in records:
        totals[record.source] = totals.get(record.source, 0) + 1
    seen: set[str] = set()
    kept: list[SourceRecord] = []
    for record in records:
        if totals[record.source] > MAX_SAME_SOURCE_RECORDS:
            if record.source in seen:
                continue
            seen.add(record.source)
        kept.append(record)
    return kept


def _combine_metrics(kept: Any, extra: Any) -> Any:
    """Two metric models of one source: the later fills fields the first left empty."""
    if not isinstance(kept, BaseModel) or not isinstance(extra, BaseModel):
        return kept
    update = {
        name: value
        for name, value in extra.__dict__.items()
        if value is not None and getattr(kept, name, None) is None
    }
    return kept.model_copy(update=update) if update else kept


def _with_barred(
    entry: FieldProvenance,
    rule: Rule,
    kind: EntityKind,
    name: str,
    barred: Sequence[SourceRecord],
) -> FieldProvenance:
    """Fold sources barred from canonical values back into the provenance.

    A barred source (``comparison_only``, or without an allowed data license)
    never donates a canonical value, but its value still shows in
    ``values``, still drives the conflict level, and still counts as dissent
    when it differs from the chosen one.
    """
    if not barred:
        return entry
    values = dict(entry.values)
    rejected = dict(entry.rejected)
    for record in barred:
        value = getattr(record.facts, name)
        if value is None:
            continue
        dumped = dump(value)
        if rule.check is not None and (reason := rule.check(value)) is not None:
            rejected.setdefault(record.source, Rejected(value=dumped, reason=reason))
            continue
        previous = values.get(record.source)
        if isinstance(previous, list) and isinstance(dumped, list):
            values[record.source] = previous + [
                item for item in dumped if item not in previous
            ]
        else:
            values.setdefault(record.source, dumped)
    changed = entry.model_copy(update={"values": values, "rejected": rejected})
    if rule.strategy is Strategy.ANY_TRUE:
        result = any(
            value
            for source, value in values.items()
            if source not in {record.source for record in barred}
        )
        flags = {source: bool(value) for source, value in values.items()}
        differs = len(set(flags.values())) > 1
        return changed.model_copy(
            update={
                "conflict": ConflictLevel.CONFLICT if differs else ConflictLevel.NONE,
                "dissent": [s for s, v in flags.items() if v != result],
                "chosen": [
                    s
                    for s, v in flags.items()
                    if v == result and s not in {r.source for r in barred}
                ],
            }
        )
    if rule.strategy is not Strategy.AUTHORITY or rule.compare is None:
        return changed
    winner = next(iter(entry.chosen), None)
    if winner is None:
        # No canonical winner: the conflict level still says how far the
        # shown values disagree.
        if not values:
            return changed
        typed = {
            source: _validator(kind, name).validate_python(value)
            for source, value in values.items()
        }
        return changed.model_copy(
            update={"conflict": rule.compare(list(typed.values()))}
        )
    if winner not in values:
        return changed
    typed = {
        source: _validator(kind, name).validate_python(value)
        for source, value in values.items()
    }
    conflict = rule.compare(list(typed.values()))
    return changed.model_copy(
        update={
            "conflict": conflict,
            "dissent": [
                source
                for source, value in typed.items()
                if source != winner
                and rule.compare([typed[winner], value]) is not ConflictLevel.NONE
            ],
        }
    )


def fuse_cluster(group: Cluster, policy: FusionPolicy | None = None) -> AnyEntity:
    """Fuse the records of one cluster into the canonical model of its kind."""
    policy = policy or FusionPolicy()
    spec = KINDS[group.kind]
    records = group.records
    kept = _trimmed(records)
    barred = [
        record for record in kept if not policy.is_canonical_source(record.source)
    ]
    barred_sources = {record.source for record in barred}
    field_records = [record for record in kept if record.source not in barred_sources]
    fused: dict[str, Any] = {}
    provenance: dict[str, FieldProvenance] = {}
    winners: dict[str, SourceRecord] = {}
    rules = rules_of(spec.facts)
    for name, rule in rules.items():
        if rule.follows is not None:
            continue
        if rule.fuser is not None:
            value, entry = rule.fuser(field_records, policy, name)
            if (
                entry is not None
                and entry.chosen
                and any(other.follows == name for other in rules.values())
            ):
                # A field that follows one with its own fuser takes its
                # value from the fuser's chosen source, its first record in
                # field order.
                winner = next(
                    (
                        record
                        for record in _sorted(field_records, policy, group.kind, name)
                        if record.source == entry.chosen[0]
                        and getattr(record.facts, name) is not None
                    ),
                    None,
                )
                if winner is not None:
                    winners[name] = winner
        elif rule.strategy is Strategy.AUTHORITY:
            value, winner, entry = _authority(
                rule, group.kind, name, field_records, policy
            )
            if winner is not None:
                winners[name] = winner
        elif rule.strategy is Strategy.UNION:
            value, entry = _union(rule, group.kind, name, field_records, policy)
        else:
            value, entry = _any_true(name, field_records)
        if entry is not None:
            entry = _with_barred(entry, rule, group.kind, name, barred)
            fused[name] = value
            provenance[name] = entry
        else:
            # No canonical value: every donor is barred, or no source states
            # the field. Barred values still get their provenance entry,
            # with an empty ``chosen``.
            entry = _with_barred(
                FieldProvenance(strategy=rule.strategy, chosen=[], values={}),
                rule,
                group.kind,
                name,
                barred,
            )
            if entry.values or entry.rejected:
                provenance[name] = entry
    for name, rule in rules.items():
        if rule.follows is None or rule.follows not in winners:
            continue
        winner = winners[rule.follows]
        value = getattr(winner.facts, name)
        if value is None:
            continue
        fused[name] = value
        values: dict[str, Any] = {}
        for record in _sorted(field_records, policy, group.kind, name):
            item = getattr(record.facts, name)
            if item is not None:
                values.setdefault(record.source, dump(item))
        provenance[name] = _with_barred(
            FieldProvenance(
                strategy=rule.strategy, chosen=[winner.source], values=values
            ),
            rule,
            group.kind,
            name,
            barred,
        )
    record_ids: dict[str, list[str]] = {}
    metrics: dict[str, Any] = {}
    for record in records:
        record_ids.setdefault(record.source, []).append(record.record_id)
    for record in kept:
        record_metrics = getattr(record.facts, "metrics", None)
        if record_metrics is not None:
            previous = metrics.get(record.source)
            metrics[record.source] = (
                record_metrics
                if previous is None
                else _combine_metrics(previous, record_metrics)
            )
    if "metrics" in spec.canonical.model_fields:
        fused["metrics"] = metrics
    warnings = [
        CardinalityWarning(
            source=source,
            count=len(ids),
            record_ids=ids,
            merged=len(ids) <= MAX_SAME_SOURCE_RECORDS,
        )
        for source, ids in record_ids.items()
        if len(ids) > 1
    ]
    entity = spec.canonical(
        canonical_id=group.canonical_id,
        identifiers=group.identifiers,
        links=group.links,
        records=record_ids,
        warnings=warnings,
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


__all__ = [
    "MAX_SAME_SOURCE_RECORDS",
    "RuleInfo",
    "explain",
    "explain_all",
    "fuse",
    "fuse_cluster",
    "rules_of",
]
