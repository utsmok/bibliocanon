# bibliocanon

bibliocanon asks several [bibliofabric](https://github.com/utsmok/bibliofabric)
clients about one entity and fuses their records into one typed canonical
record: a `Work`, `Person`, `Organization`, `Venue`, or `Project`. Each field
records which source supplied it and which sources disagreed, and
`Canon.discrepancies` lists every disagreement with where to report a fix.

```bash
uv add bibliocanon
```

```python
import asyncio

from bibliocanon import Canon


async def main() -> None:
    async with Canon() as canon:
        work = await canon.work("https://doi.org/10.7717/peerj.4375")
    if work is not None:
        print(work.title, work.provenance["title"].chosen)


asyncio.run(main())
```

The package is experimental: its models and policies can change between
minor versions. The source, the usage guide, and the design notes live in
the [bibliocanon repository](https://github.com/utsmok/bibliocanon).
