"""Persistence and fusion run off the event loop, one transaction per round."""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pytest
from bibliofabric import BaseApiClient

from bibliocanon import (
    EntityKind,
    Link,
    LinkKind,
    Pid,
    SourceRecord,
    Store,
    WorkFacts,
    resolver as resolver_mod,
)
from bibliocanon.resolver import Resolver
from bibliocanon.sources import Fetched, SourceSpec


def _resolver(store: Store, monkeypatch: pytest.MonkeyPatch) -> Resolver:
    """A resolver over one fake source that answers every DOI with one record."""

    async def fetch(client: Any, pids: list[Pid], timeout: float) -> Fetched:
        return Fetched(found={pid: [pid] for pid in pids})

    def adapt(pid: Pid, *, fetched_at: datetime, response_id: int | None) -> Any:
        return SourceRecord(
            source="fake",
            record_id=pid.value,
            fetched_at=fetched_at,
            facts=WorkFacts(title="Title"),
            links=[Link(kind=LinkKind.SAME, pid=pid)],
        )

    spec = SourceSpec(
        name="fake",
        kind=EntityKind.WORK,
        accepts=frozenset({"doi"}),
        client=lambda: cast(BaseApiClient, FakeClient()),
        fetch=fetch,
        adapt=adapt,
    )
    monkeypatch.setattr(resolver_mod, "specs_for", lambda kind, sources: [spec])

    class FakeClient:
        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *exc: object) -> None:
            return None

        def add_response_listener(self, listener: object) -> None:
            return None

        def remove_response_listener(self, listener: object) -> None:
            return None

    return Resolver(
        EntityKind.WORK,
        store=store,
        route_by_agency=False,
        rounds=1,
    )


async def test_a_held_store_lock_does_not_stop_the_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held, release = threading.Event(), threading.Event()
    with Store(tmp_path / "s.sqlite") as store:
        resolver = _resolver(store, monkeypatch)

        def hold() -> None:
            with store.transaction():
                held.set()
                release.wait(5)

        holder = threading.Thread(target=hold)
        holder.start()
        held.wait(5)
        task = asyncio.create_task(
            resolver.resolve([Pid(scheme="doi", value="10.1/a")])
        )
        await asyncio.sleep(0.05)
        assert not task.done()  # waits for the lock, and this line still runs
        release.set()
        (resolution,) = await task
        holder.join()

    assert resolution.entity is not None


async def test_concurrent_resolves_keep_their_transactions_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A round that fails rolls back its own rows and no other round's."""
    with Store(tmp_path / "s.sqlite") as store:
        resolver = _resolver(store, monkeypatch)
        add_records = store.add_records

        def failing(records: Any, **kwargs: Any) -> None:
            add_records(records, **kwargs)
            if any(record.record_id == "10.1/bad" for record in records):
                raise OSError("disk full")

        monkeypatch.setattr(store, "add_records", failing)
        values = [f"10.1/{i}" for i in range(8)] + ["10.1/bad"]
        results = await asyncio.gather(
            *(resolver.resolve([Pid(scheme="doi", value=v)]) for v in values),
            return_exceptions=True,
        )

        assert isinstance(results[-1], OSError)
        assert {record.record_id for record in store.records()} == set(values[:-1])
        assert store.stats()["asks"] == len(values) - 1
