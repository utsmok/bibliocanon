# bibliocanon

bibliocanon asks several [bibliofabric](https://github.com/utsmok/bibliofabric) clients about one
entity and fuses their records into one typed canonical record: a `Work`,
`Person`, `Organization`, `Venue`, or `Project`. Each field records which
source supplied it and which sources disagreed, and `Canon.discrepancies`
lists every disagreement with where to report a fix.

The package is experimental and not published. See
[the usage page](../../docs/bibliocanon/index.md) for examples and
[the design page](../../docs/bibliocanon/design.md) for how it works and why.
