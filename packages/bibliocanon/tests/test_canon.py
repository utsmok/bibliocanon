import sqlite3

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
        (
            EntityKind.PROJECT,
            "award:ROR:05f450277/proj-1",
            Pid(scheme="award", value="ror:05f450277/PROJ-1"),
        ),
        (
            EntityKind.PROJECT,
            "award:fundref:501100003246/R01CA258298",
            Pid(scheme="award", value="fundref:501100003246/R01CA258298"),
        ),
        (
            EntityKind.VENUE,
            "https://portal.issn.org/resource/ISSN/0028-0836",
            Pid(scheme="issn", value="0028-0836"),
        ),
        (
            EntityKind.ORGANIZATION,
            "https://isni.org/isni/0000000121032683",
            Pid(scheme="isni", value="0000000121032683"),
        ),
        (
            EntityKind.ORGANIZATION,
            "https://viaf.org/viaf/123456",
            Pid(scheme="viaf", value="123456"),
        ),
        (
            EntityKind.ORGANIZATION,
            "https://d-nb.info/gnd/118540238",
            Pid(scheme="gnd", value="118540238"),
        ),
        (
            EntityKind.WORK,
            "https://arxiv.org/abs/1902.06646",
            Pid(scheme="arxiv", value="1902.06646"),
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
        store = canon.store
        assert store is not None
        assert store.records() == []
    assert path.exists()
    with pytest.raises(sqlite3.ProgrammingError):
        store.records()
