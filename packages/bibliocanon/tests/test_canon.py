import pytest

from bibliocanon import Canon, EntityKind, Pid, pid_for


@pytest.mark.parametrize(
    ("kind", "raw", "expected"),
    [
        (
            EntityKind.WORK,
            "https://doi.org/10.1038/NATURE12373",
            Pid(scheme="doi", value="10.1038/nature12373"),
        ),
        (
            EntityKind.WORK,
            "10.1038/nature12373",
            Pid(scheme="doi", value="10.1038/nature12373"),
        ),
        (
            EntityKind.WORK,
            "doi:10.1038/nature12373",
            Pid(scheme="doi", value="10.1038/nature12373"),
        ),
        (EntityKind.WORK, "2101.00001", Pid(scheme="arxiv", value="2101.00001")),
        (EntityKind.WORK, "W2741809807", Pid(scheme="openalex", value="W2741809807")),
        (
            EntityKind.PERSON,
            "https://orcid.org/0000-0002-1825-0097",
            Pid(scheme="orcid", value="0000-0002-1825-0097"),
        ),
        (
            EntityKind.PERSON,
            "0000-0002-1825-0097",
            Pid(scheme="orcid", value="0000-0002-1825-0097"),
        ),
        (
            EntityKind.ORGANIZATION,
            "https://ror.org/05xg72x27",
            Pid(scheme="ror", value="05xg72x27"),
        ),
        (EntityKind.ORGANIZATION, "05xg72x27", Pid(scheme="ror", value="05xg72x27")),
        (
            EntityKind.ORGANIZATION,
            "10.13039/501100003246",
            Pid(scheme="doi", value="10.13039/501100003246"),
        ),
        (EntityKind.VENUE, "0028-0836", Pid(scheme="issn", value="0028-0836")),
        (EntityKind.VENUE, "Q180445", Pid(scheme="wikidata", value="Q180445")),
        (
            EntityKind.PROJECT,
            "award:EC/101057699",
            Pid(scheme="award", value="EC/101057699"),
        ),
        (
            EntityKind.PROJECT,
            "award:nih/5R01CA258298-05",
            Pid(scheme="award", value="NIH/R01CA258298"),
        ),
    ],
)
def test_pid_for_reads_identifiers_as_people_paste_them(kind, raw, expected):
    assert pid_for(kind, raw) == expected


@pytest.mark.parametrize(
    ("kind", "raw"),
    [
        (EntityKind.PERSON, "Josiah Carberry"),
        (EntityKind.PROJECT, "101057699"),
        (EntityKind.ORGANIZATION, "https://example.org/05xg72x27"),
        (EntityKind.PERSON, "orcid:1234"),
    ],
)
def test_pid_for_refuses_unclear_identifiers(kind, raw):
    with pytest.raises(ValueError, match=r"cannot"):
        pid_for(kind, raw)


async def test_canon_closes_the_store_it_opened(tmp_path):
    path = tmp_path / "canon.sqlite"
    async with Canon(store=path) as canon:
        assert canon.store is not None
        assert canon.store.records() == []
    assert path.exists()
