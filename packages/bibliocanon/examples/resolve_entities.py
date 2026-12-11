"""Resolve one entity of each kind and write a discrepancy report.

Usage: uv run python packages/bibliocanon/examples/resolve_entities.py

Prints each canonical entity's id and sources, then writes every
disagreement between the sources to ``discrepancies.md`` and
``discrepancies.csv`` in the current directory.
"""

import asyncio
from pathlib import Path

from bibliocanon import Canon, Resolution, agreement, to_csv, to_markdown

IDS = {
    "works": ["10.1038/s41467-019-10468-7"],
    "persons": ["0000-0002-1825-0097"],
    "organizations": ["https://ror.org/006hf6230", "10.13039/501100003246"],
    "venues": ["0028-0836"],
    "projects": ["award:EC/101057699"],
}


async def main() -> None:
    results: list[Resolution] = []
    async with Canon(store="canon.sqlite") as canon:
        results += await canon.works(IDS["works"])
        results += await canon.persons(IDS["persons"])
        results += await canon.organizations(IDS["organizations"])
        results += await canon.venues(IDS["venues"])
        results += await canon.projects(IDS["projects"])
    for result in results:
        entity = result.entity
        answered = ", ".join(result.sources_answered) or "no source"
        if entity is None:
            print(f"{result.query}: not found ({answered})")
            continue
        print(f"{result.query}: {entity.canonical_id} from {answered}")
        for failure in result.failures:
            print(f"   {failure.source} failed: {failure.error_type}")
    found = Canon.discrepancies(results)
    Path("discrepancies.md").write_text(to_markdown(found), encoding="utf-8")
    Path("discrepancies.csv").write_text(to_csv(found), encoding="utf-8")
    print(f"{len(found)} discrepancies written to discrepancies.md and .csv")
    entities = [result.entity for result in results if result.entity is not None]
    for row in agreement(entities):
        if row.agreed < row.compared:
            print(
                f"{row.kind} {row.field}: {row.left} and {row.right} agree"
                f" on {row.agreed} of {row.compared}"
            )


if __name__ == "__main__":
    asyncio.run(main())
