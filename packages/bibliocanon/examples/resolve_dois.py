"""Resolve DOIs into fused works and print their conflicts and BibTeX.

Usage: uv run python packages/bibliocanon/examples/resolve_dois.py [DOI ...]

The raw HTTP bodies and the source records go to ``canon.sqlite`` in the
current directory, so ``Store("canon.sqlite").fuse()`` can rebuild the works
later without network access.
"""

import asyncio
import sys

from bibliocanon import Store, WorkResolver, to_bibtex

DOIS = [
    "10.1002/adma.201806590",
    "10.1038/s41467-019-10468-7",
    "10.5281/zenodo.10932956",
]


async def main(dois: list[str]) -> None:
    with Store("canon.sqlite") as store:
        results = await WorkResolver(store=store).resolve(dois)
    for result in results:
        print(f"== {result.doi}")
        for failure in result.failures:
            print(f"   {failure.source} failed: {failure.error_type}")
        if result.work is None:
            print("   no source has this DOI")
            continue
        work = result.work
        print(f"   {work.canonical_id} from {sorted(work.records)}")
        for name, entry in work.conflicts().items():
            print(f"   conflict in {name}: {entry.values}")
        print(to_bibtex(work))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or DOIS))
