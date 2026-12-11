"""Resolve DOIs into fused works and print their conflicts and BibTeX.

Usage: uv run python packages/bibliocanon/examples/resolve_dois.py [DOI ...]

The raw HTTP bodies and the source records go to ``canon.sqlite`` in the
current directory, so ``Store("canon.sqlite").fuse()`` can rebuild the works
later without network access.
"""

import asyncio
import sys

from bibliocanon import Canon, Work, to_bibtex, to_markdown

DOIS = [
    "10.1002/adma.201806590",
    "10.1038/s41467-019-10468-7",
    "10.5281/zenodo.10932956",
]


async def main(dois: list[str]) -> None:
    async with Canon(store="canon.sqlite") as canon:
        results = await canon.works(dois)
    for result in results:
        print(f"== {result.query}")
        for failure in result.failures:
            print(f"   {failure.source} failed: {failure.error_type}")
        work = result.entity
        if not isinstance(work, Work):
            print("   no source has this DOI")
            continue
        print(f"   {work.canonical_id} from {sorted(work.records)}")
        print(to_markdown(Canon.discrepancies([work])))
        print(to_bibtex(work))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or DOIS))
