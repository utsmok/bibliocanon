# bibliocanon

bibliocanon asks several [bibliofabric](https://github.com/utsmok/bibliofabric)
clients about one entity and fuses their records into one typed canonical
record: a `Work`, `Person`, `Organization`, `Venue`, or `Project`. Each field
records which source supplied it and which sources disagreed, and
`Canon.discrepancies` lists every disagreement with where to report a fix.

The repository holds two packages. The fusion library is published on PyPI
as `bibliocanon`; the dashboard is not published.

- [`packages/bibliocanon`](packages/bibliocanon) is the fusion library.
  [The usage page](https://utsmok.github.io/bibliocanon/) has examples,
  [the design page](https://utsmok.github.io/bibliocanon/design/) explains
  how it works, and
  [the API reference](https://utsmok.github.io/bibliocanon/reference/)
  lists every class.
- [`packages/dashboard`](packages/dashboard) is a local web dashboard. It
  calls any bibliofabric client from a form, resolves identifiers into fused
  records, and lets you dismiss known disagreements, pin values, and preview
  a different source order.

```bash
uv sync --all-packages --all-groups
uv run bibliocanon dashboard
```
