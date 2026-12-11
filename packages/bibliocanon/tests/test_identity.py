import pytest

from bibliocanon import EntityKind, LinkKind, PersonFacts, Pid, canonical_id, cluster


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


def test_canonical_id_uses_the_kind_scheme_order():
    assert canonical_id(
        EntityKind.WORK,
        [Pid(scheme="openaire", value="x"), Pid(scheme="pmid", value="7")],
    ) == ("urn:biblio:work:pmid:7")
    assert (
        canonical_id(
            EntityKind.ORGANIZATION,
            [
                Pid(scheme="doi", value="10.13039/501100003246"),
                Pid(scheme="ror", value="04jsz6e67"),
            ],
        )
        == "urn:biblio:organization:ror:04jsz6e67"
    )
    with pytest.raises(ValueError, match="at least one identifier"):
        canonical_id(EntityKind.WORK, [])


def test_bridge_record_never_joins_two_values_of_a_unique_scheme(make_record):
    first = make_record(
        "orcid", "A", same=["orcid:0000-0002-1825-0097"], facts=PersonFacts(name="A")
    )
    second = make_record(
        "orcid", "B", same=["orcid:0000-0001-5109-3700"], facts=PersonFacts(name="B")
    )
    bridge = make_record(
        "openalex",
        "A1",
        same=["orcid:0000-0002-1825-0097", "orcid:0000-0001-5109-3700", "openalex:A1"],
        facts=PersonFacts(name="A"),
    )

    groups = cluster([first, second, bridge])

    orcids = [
        [pid.value for pid in group.identifiers if pid.scheme == "orcid"]
        for group in groups
    ]
    assert all(len(values) <= 1 for values in orcids)
    assert sorted(value for values in orcids for value in values) == [
        "0000-0001-5109-3700",
        "0000-0002-1825-0097",
    ]
    conflicts = [c for group in groups for c in group.identity_conflicts]
    assert conflicts
    assert conflicts[0].scheme == "orcid"
    assert "openalex:A1" in conflicts[0].records


def test_kinds_never_cluster_together(make_record):
    work = make_record("crossref", "w", same=["wikidata:Q1"])
    person = make_record(
        "wikidata", "Q1", same=["wikidata:Q1"], facts=PersonFacts(name="X")
    )

    groups = cluster([work, person])

    assert sorted(group.kind for group in groups) == [
        EntityKind.PERSON,
        EntityKind.WORK,
    ]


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


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0028-0836", "0028-0836"),
        ("2041-1723", "2041-1723"),
        ("1234-5679", "1234-5679"),
        ("1234-567X", None),
        ("1234-5678", None),
    ],
)
def test_pid_rejects_an_issn_with_a_wrong_check_digit(raw, expected):
    """The mod-11 digit gates ``issn`` and ``issnl`` alike."""
    pid = Pid.of("issn", raw)
    issn_l = Pid.of("issnl", raw)
    assert (pid.value if pid else None) == expected
    assert (issn_l.value if issn_l else None) == expected


def test_conflicting_dois_or_pmids_never_merge_behind_a_shared_scheme(make_record):
    # Two records share a DOI (a scheme any number of records may carry) but
    # name different PMIDs, and DOI ranks before PMID, so the PMID values
    # must be known before any union runs: the records stay two clusters.
    first = make_record("crossref", "a", same=["doi:10.1000/a", "pmid:111"])
    second = make_record("openalex", "W1", same=["doi:10.1000/a", "pmid:222"])

    groups = cluster([first, second])

    assert len(groups) == 2
    assert {group.canonical_id for group in groups} == {
        "urn:biblio:work:doi:10.1000/a",
        "urn:biblio:work:pmid:222",
    }
    assert all(group.identity_conflicts for group in groups)

    # The same DOI with the same PMID still merges.
    (work,) = cluster(
        [
            first,
            make_record("openalex", "W1", same=["doi:10.1000/a", "pmid:111"]),
        ]
    )
    assert work.canonical_id == "urn:biblio:work:doi:10.1000/a"
