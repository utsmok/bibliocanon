from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

import pytest

from bibliocanon import Link, LinkKind, Pid, SourceRecord, WorkFacts

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)

type MakeRecord = Callable[..., SourceRecord]


def _pid(text: str) -> Pid:
    scheme, _, value = text.partition(":")
    pid = Pid.of(scheme, value)
    assert pid is not None, text
    return pid


@pytest.fixture
def make_record() -> MakeRecord:
    """Build a record from ``"scheme:value"`` strings and :class:`WorkFacts` fields."""

    def build(
        source: str,
        record_id: str,
        *,
        same: Sequence[str] = (),
        links: Sequence[tuple[LinkKind, str]] = (),
        **facts: Any,
    ) -> SourceRecord:
        return SourceRecord(
            source=source,
            record_id=record_id,
            fetched_at=FETCHED_AT,
            links=[Link(kind=LinkKind.SAME, pid=_pid(text)) for text in same]
            + [Link(kind=kind, pid=_pid(text)) for kind, text in links],
            facts=WorkFacts.model_validate(facts),
        )

    return build
