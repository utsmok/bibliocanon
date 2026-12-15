"""Per-request timeout isolation in the shared fetch helpers."""

import asyncio
from typing import Any

from bibliocanon.model import Pid
from bibliocanon.sources.base import batch, per_pid


def pid(text: str) -> Pid:
    built = Pid.of(*text.split(":", 1))
    assert built is not None
    return built


async def test_per_pid_timeout_fails_one_pid_only() -> None:
    async def call(requested: Pid) -> list[Any]:
        if requested.value == "10.1234/slow":
            await asyncio.sleep(1.0)
        return ["model"]

    fetched = await per_pid(
        call, [pid("doi:10.1234/fast"), pid("doi:10.1234/slow")], timeout=0.05
    )

    assert set(fetched.found) == {pid("doi:10.1234/fast")}
    [(slow, error)] = fetched.errors.items()
    assert slow == pid("doi:10.1234/slow")
    assert isinstance(error, TimeoutError)


async def test_batch_timeout_fails_the_ids_of_its_request() -> None:
    async def call(values: list[str]) -> dict[str, Any]:
        await asyncio.sleep(1.0)
        return {}

    pids = [pid("doi:10.1234/a"), pid("doi:10.1234/b")]
    fetched = await batch(call, pids, pid, timeout=0.05)

    assert fetched.found == {}
    assert set(fetched.errors) == set(pids)
    assert all(isinstance(error, TimeoutError) for error in fetched.errors.values())
