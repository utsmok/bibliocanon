import pytest

from bibliocanon import LinkKind, Pid, canonical_id, cluster


def test_version_links_never_join_clusters(make_record):
    # OpenAlex puts the arXiv id on the version of record, and OpenAIRE lists
    # the arXiv DOI on an instance; the arXiv record stays its own work.
    vor = "doi:10.1038/s41467-019-10468-7"
    arxiv_doi = "doi:10.48550/arxiv.1807.04312"
    records = [
        make_record(
            "openalex",
            "W1",
            same=[vor, "openalex:W1"],
            links=[(LinkKind.VERSION, "arxiv:1807.04312")],
        ),
        make_record(
            "openaire", "oa1", same=[vor], links=[(LinkKind.VERSION, arxiv_doi)]
        ),
        make_record("crossref", vor.removeprefix("doi:"), same=[vor]),
        make_record("datacite", "arxiv", same=[arxiv_doi]),
    ]

    groups = cluster(records)

    assert [sorted(r.source for r in g.records) for g in groups] == [
        ["crossref", "openaire", "openalex"],
        ["datacite"],
    ]
    first = groups[0]
    assert first.canonical_id == "urn:biblio:work:doi:10.1038/s41467-019-10468-7"
    assert [(link.kind, str(link.pid), link.sources) for link in first.links] == [
        (LinkKind.VERSION, "doi:10.48550/arxiv.1807.04312", ["openaire"]),
        (LinkKind.VERSION, "arxiv:1807.04312", ["openalex"]),
    ]


def test_shared_pmid_joins_records_transitively(make_record):
    records = [
        make_record("openalex", "W1", same=["doi:10.1000/a", "pmid:123"]),
        make_record("europepmc", "MED:123", same=["pmid:123", "pmcid:PMC9"]),
        make_record("opencitations", "br/1", same=["pmcid:PMC9"]),
    ]

    (group,) = cluster(records)

    assert [str(pid) for pid in group.identifiers] == [
        "doi:10.1000/a",
        "pmid:123",
        "pmcid:PMC9",
    ]


def test_record_without_identifiers_is_named_by_source():
    assert canonical_id(
        [Pid(scheme="openaire", value="x"), Pid(scheme="pmid", value="7")]
    ) == ("urn:biblio:work:pmid:7")
    with pytest.raises(ValueError, match="at least one identifier"):
        canonical_id([])


@pytest.mark.parametrize(
    ("scheme", "raw", "expected"),
    [
        (
            "doi",
            "https://doi.org/10.1038/S41467-019-10468-7",
            "10.1038/s41467-019-10468-7",
        ),
        ("orcid", "https://orcid.org/0000-0002-1825-009x", "0000-0002-1825-009X"),
        ("issn", "0028-0836", "0028-0836"),
        ("doi", "not a doi", None),
        ("orcid", "12345", None),
        ("pmid", " ", None),
    ],
)
def test_pid_normalizes_and_rejects_malformed(scheme, raw, expected):
    pid = Pid.of(scheme, raw)
    assert (pid.value if pid else None) == expected
