"""Curated corrections and triage: dismissals, pinned values, and what-if comparison.

A curator dismisses disagreement classes that need no action every run
(:class:`Dismissal`), pins one field of one entity to a value of their choice
(:class:`Pin`), and previews what another :class:`~bibliocanon.rules.FusionPolicy`
would change (:func:`compare_fusions`). The :class:`~bibliocanon.store.Store`
persists the first two and applies pins in :meth:`~bibliocanon.store.Store.fuse`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, TypeAdapter, ValidationError

from .model import Canonical, ConflictLevel, EntityKind, FieldProvenance, Strategy, dump
from .record import KINDS, AnyEntity

if TYPE_CHECKING:
    from .discrepancies import Discrepancy

DismissReason = Literal[
    "source_error", "known_difference", "not_relevant", "fixed_upstream"
]

#: The fields every entity carries for bookkeeping; pins never touch them.
_INFRA_FIELDS = frozenset(Canonical.model_fields)


class Dismissal(BaseModel):
    """One disagreement class a curator has triaged and does not want reported.

    A dismissal with ``level`` :attr:`~bibliocanon.model.ConflictLevel.CONFLICT`
    also covers minor disagreements of the same kind and field; a minor one
    covers only minor ones.
    """

    id: int | None = None
    kind: EntityKind
    field: str
    """A fused field name (``title``, ``publisher``), ``identity.<scheme>``, or
    ``possible_duplicate``; the names :class:`~bibliocanon.discrepancies.Discrepancy`
    uses."""
    sources: tuple[str, ...] = ()
    """The sources the disagreement is between (a sorted pair); empty matches any sources."""
    level: ConflictLevel
    reason: DismissReason
    note: str | None = None
    created_at: datetime | None = None


class Pin(BaseModel):
    """One field of one entity that a curator has fixed to one value.

    Fusion (or :func:`apply_pins`) sets the field to that value and marks its
    provenance as pinned, so downstream readers see the curator's choice.
    """

    id: int | None = None
    kind: EntityKind
    canonical_id: str
    field: str
    source: str | None = None
    """Take this source's value from the field's provenance; ``None`` pairs with
    an explicit :attr:`value` instead."""
    value: Any = None
    """The explicit value, as JSON, used when :attr:`source` is ``None``."""
    note: str | None = None
    created_at: datetime | None = None


class FusionChange(BaseModel):
    """One field that a different fusion policy would set to another value."""

    canonical_id: str
    field: str
    before: Any
    """The value the default policy produced, JSON-dumped."""
    after: Any
    before_sources: list[str]
    after_sources: list[str]


def dismissed_by(
    item: Discrepancy, dismissals: Iterable[Dismissal]
) -> Dismissal | None:
    """Return the first dismissal that covers ``item``, or ``None``.

    A dismissal matches when its kind and field are the item's, its
    :attr:`Dismissal.sources` name exactly the sources that disagree (the
    chosen and dissenting ones) or are empty, and its level covers the item's
    level: a ``conflict`` dismissal covers minor and conflict items, a
    ``minor`` dismissal only minor ones.
    """
    involved = set(item.chosen) | set(item.dissent)
    for dismissal in dismissals:
        if dismissal.kind != item.kind or dismissal.field != item.field:
            continue
        if dismissal.sources and set(dismissal.sources) != involved:
            continue
        if (
            dismissal.level is not ConflictLevel.CONFLICT
            and dismissal.level != item.level
        ):
            continue
        return dismissal
    return None


def _pin_value(entity: AnyEntity, pin: Pin) -> tuple[Any, list[str]] | None:
    """The value and chosen sources a pin sets on ``entity``, or ``None`` to skip it.

    A source pin skips when the field has no provenance or the source gave no
    value. Either value must pass the canonical field's validation; provenance
    holds JSON dumps, so a source value is validated back into its type.
    """
    spec = KINDS[entity.KIND]
    if pin.field in _INFRA_FIELDS or pin.field not in spec.canonical.model_fields:
        return None
    if pin.source is not None:
        entry = entity.provenance.get(pin.field)
        if entry is None or pin.source not in entry.values:
            return None
        raw, chosen = entry.values[pin.source], [pin.source]
    else:
        raw, chosen = pin.value, ["curator"]
    annotation = spec.canonical.model_fields[pin.field].annotation
    try:
        value = TypeAdapter(Any if annotation is None else annotation).validate_python(
            raw
        )
    except ValidationError:
        return None
    return value, chosen


def apply_pins[T: AnyEntity](entity: T, pins: Iterable[Pin]) -> T:
    """Return ``entity`` with every pin for it applied, in order.

    Each pin sets the field to the pinned value (validated against the
    canonical model's annotation), marks
    :attr:`~bibliocanon.model.FieldProvenance.pinned`, and lists the pin's
    source, or ``["curator"]`` for an explicit value, as the field's chosen
    sources. A pin whose source gave no value for the field, or whose explicit
    value fails validation, changes nothing.
    """
    result = entity
    for pin in pins:
        if pin.kind != result.KIND or pin.canonical_id != result.canonical_id:
            continue
        applied = _pin_value(result, pin)
        if applied is None:
            continue
        value, chosen = applied
        entry = result.provenance.get(pin.field)
        provenance: FieldProvenance = (
            entry.model_copy(update={"pinned": True, "chosen": chosen})
            if entry is not None
            else FieldProvenance(
                strategy=Strategy.AUTHORITY, chosen=chosen, values={}, pinned=True
            )
        )
        result = result.model_copy(
            update={
                pin.field: value,
                "provenance": {**result.provenance, pin.field: provenance},
            }
        )
    return result


def _compared(entity: AnyEntity) -> set[str]:
    """The fused fields of ``entity`` that carry provenance."""
    fields = frozenset(KINDS[entity.KIND].canonical.model_fields)
    return {name for name in entity.provenance if name not in _INFRA_FIELDS} & fields


def compare_fusions(
    before: Sequence[AnyEntity], after: Sequence[AnyEntity]
) -> list[FusionChange]:
    """List the fields where fusing under another policy changed a value.

    Entities pair by ``canonical_id``; pairs that lack one side, and fields
    whose value stayed the same, produce no entry.
    """
    previous = {entity.canonical_id: entity for entity in before}
    changes: list[FusionChange] = []
    for entity in after:
        old = previous.get(entity.canonical_id)
        if old is None:
            continue
        for name in sorted(_compared(old) | _compared(entity)):
            old_value = dump(getattr(old, name, None))
            new_value = dump(getattr(entity, name, None))
            if old_value == new_value:
                continue
            old_entry = old.provenance.get(name)
            new_entry = entity.provenance.get(name)
            changes.append(
                FusionChange(
                    canonical_id=entity.canonical_id,
                    field=name,
                    before=old_value,
                    after=new_value,
                    before_sources=old_entry.chosen if old_entry else [],
                    after_sources=new_entry.chosen if new_entry else [],
                )
            )
    return changes


__all__ = [
    "DismissReason",
    "Dismissal",
    "FusionChange",
    "Pin",
    "apply_pins",
    "compare_fusions",
    "dismissed_by",
]
