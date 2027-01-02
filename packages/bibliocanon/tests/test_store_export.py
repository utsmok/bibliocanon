import io
import json
import sqlite3
import stat
from datetime import UTC, datetime

import httpx
import pyarrow.parquet as pq

from bibliocanon import (
    EntityKind,
    FusionPolicy,
    Link,
    LinkKind,
    PartialDate,
    PersonFacts,
    PersonRef,
    Pid,
    SourceRecord,
    Store,
    VenueRef,
    Work,
    WorkType,
    fuse,
    to_bibtex,
    to_csl_json,
    to_parquet,
)

DOI = "doi:10.1016/j.memsci.2019.117761"


def _records(make_record):
    return [
        make_record(
            "crossref",
            "10.1016/j.memsci.2019.117761",
            same=[DOI],
            links=[(LinkKind.PART, "doi:10.1016/s0376-7388(20)x0003-5")],
            title="Fouling of <i>membranes</i> & spacers",
            type=WorkType.ARTICLE,
            issued=PartialDate(year=2020, month=3),
            venue=VenueRef(
                name="Journal of Membrane Science",
                issns=["0376-7388"],
                issn_l="0376-7388",
            ),
            volume="597",
            pages="117761",
            authors=[PersonRef(name="Ana Silva", given="Ana", family="Silva")],
        ),
        make_record(
            "openalex",
            "W2990",
            same=[DOI, "openalex:W2990"],
            title="Fouling of membranes and spacers",
        ),
    ]


def test_store_round_trip_refuses_offline_under_another_policy(make_record, tmp_path):
    records = _records(make_record)
    path = tmp_path / "canon.sqlite"
    with Store(path) as store:
        store.add_records(records)
        store.add_records(records[:1])

    with Store(path) as store:
        loaded = store.records()
        (default,) = store.fuse()
        assert isinstance(default, Work)
        (alex_first,) = store.fuse(
            FusionPolicy(kinds={EntityKind.WORK: ("openalex", "crossref")})
        )
        assert isinstance(alex_first, Work)

    assert loaded == records
    assert default == fuse(records)[0]
    assert alex_first.title == "Fouling of membranes and spacers"
    assert alex_first.provenance["title"].chosen == ["openalex"]


def test_store_keeps_kinds_apart(make_record):
    person = SourceRecord(
        source="orcid",
        record_id="0000-0002-1825-0097",
        fetched_at=datetime(2026, 12, 11, tzinfo=UTC),
        links=[
            Link(
                kind=LinkKind.SAME, pid=Pid(scheme="orcid", value="0000-0002-1825-0097")
            )
        ],
        facts=PersonFacts(name="Josiah Carberry"),
    )
    with Store() as store:
        store.add_records([*_records(make_record), person])

        assert store.records(EntityKind.PERSON) == [person]
        assert [entity.kind for entity in store.fuse(kind=EntityKind.WORK)] == [
            EntityKind.WORK
        ]
        assert {entity.kind for entity in store.fuse()} == {
            EntityKind.WORK,
            EntityKind.PERSON,
        }


def test_store_keeps_response_bodies_as_received():
    request = httpx.Request("GET", "https://api.openalex.org/works?filter=doi:10.1/x")
    response = httpx.Response(
        200, content=b'{"results": [{"issn": null}]}', request=request
    )

    with Store() as store:
        response_id = store.add_response("openalex", response)
        assert store.response_body(response_id) == b'{"results": [{"issn": null}]}'


def test_store_redacts_credentials_and_sets_0600(tmp_path):
    path = tmp_path / "canon.sqlite"
    request = httpx.Request(
        "GET", "https://api.example.org/works?api_key=sekrit&filter=doi:10.1/x"
    )
    response = httpx.Response(200, content=b'{"ok": 1}', request=request)
    with Store(path) as store:
        response_id = store.add_response("openalex", response)
        meta = store.response_meta(response_id)
        assert "sekrit" not in meta.url
        assert "api_key=***" in meta.url
        assert meta.size == len(b'{"ok": 1}')
        assert store.response_body(response_id) == b'{"ok": 1}'
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    db.close()


def test_store_reads_uncompressed_legacy_rows(tmp_path):
    path = tmp_path / "legacy.sqlite"
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE responses ("
        " id INTEGER PRIMARY KEY, source TEXT NOT NULL, method TEXT NOT NULL,"
        " url TEXT NOT NULL, status INTEGER NOT NULL, content_type TEXT,"
        " body BLOB NOT NULL, fetched_at TEXT NOT NULL)"
    )
    db.execute(
        "INSERT INTO responses (source, method, url, status, content_type, body,"
        " fetched_at) VALUES ('openalex', 'GET', 'https://x', 200, NULL, ?, ?)",
        (b'{"a": 1}', "2020-01-01T00:00:00+00:00"),
    )
    db.commit()
    db.close()
    with Store(path) as store:
        assert store.response_body(1) == b'{"a": 1}'
        assert store.response_meta(1).size == len(b'{"a": 1}')


def test_latest_ask_filters_by_entity():
    asked_at = datetime(2026, 12, 11, tzinfo=UTC)
    with Store() as store:
        for entity in ("work", "project"):
            store.add_ask(
                source="openalex",
                entity=entity,
                scheme="doi",
                value="10.1/x",
                outcome="found",
                record_keys=[],
                response_ids=[],
                asked_at=asked_at,
            )
        work = store.latest_ask("openalex", "doi", "10.1/x", entity="work")
        project = store.latest_ask("openalex", "doi", "10.1/x", entity="project")
        assert work is not None and work.entity == "work"
        assert project is not None and project.entity == "project"
        assert store.latest_ask("openalex", "doi", "10.1/x", entity="venue") is None


def test_add_ask_can_batch_commits(tmp_path):
    asked_at = datetime(2026, 12, 11, tzinfo=UTC)
    path = tmp_path / "canon.sqlite"
    with Store(path) as store:
        store.add_ask(
            source="crossref",
            entity="work",
            scheme="doi",
            value="10.1/x",
            outcome="not_found",
            record_keys=[],
            response_ids=[],
            asked_at=asked_at,
            commit=False,
        )
        store.add_ask(
            source="crossref",
            entity="work",
            scheme="doi",
            value="10.1/y",
            outcome="found",
            record_keys=[],
            response_ids=[],
            asked_at=asked_at,
            commit=False,
        )
        # Another connection sees the asks only once they are committed.
        other = sqlite3.connect(path)
        count = "SELECT COUNT(*) FROM asks"
        assert other.execute(count).fetchone()[0] == 0
        store.commit()
        assert other.execute(count).fetchone()[0] == 2
        other.close()


def test_exports(make_record):
    (work,) = fuse(_records(make_record))
    assert isinstance(work, Work)

    assert to_csl_json(work) == {
        "id": "urn:biblio:work:doi:10.1016/j.memsci.2019.117761",
        "type": "article-journal",
        "title": "Fouling of <i>membranes</i> & spacers",
        "container-title": "Journal of Membrane Science",
        "ISSN": "0376-7388",
        "volume": "597",
        "page": "117761",
        "DOI": "10.1016/j.memsci.2019.117761",
        "issued": {"date-parts": [[2020, 3]]},
        "author": [{"family": "Silva", "given": "Ana"}],
    }
    assert to_bibtex(work) == (
        "@article{silva2020fouling,\n"
        "  title = {Fouling of <i>membranes</i> \\& spacers},\n"
        "  author = {Silva, Ana},\n"
        "  journal = {Journal of Membrane Science},\n"
        "  year = {2020},\n"
        "  volume = {597},\n"
        "  pages = {117761},\n"
        "  doi = {10.1016/j.memsci.2019.117761},\n"
        "  issn = {0376-7388}\n"
        "}\n"
    )


def test_parquet_round_trip(make_record):
    work = fuse(_records(make_record))[0]
    person = fuse(
        [
            SourceRecord(
                source="orcid",
                record_id="0000-0002-1825-0097",
                fetched_at=datetime(2026, 12, 11, tzinfo=UTC),
                links=[
                    Link(
                        kind=LinkKind.SAME,
                        pid=Pid(scheme="orcid", value="0000-0002-1825-0097"),
                    )
                ],
                facts=PersonFacts(name="Josiah Carberry"),
            )
        ]
    )[0]

    table = pq.read_table(io.BytesIO(to_parquet([work, person])))

    assert table.column_names == [
        "kind",
        "canonical_id",
        "label",
        "identifiers",
        "payload",
    ]
    work_row, person_row = table.to_pylist()
    assert work_row["kind"] == "work"
    assert work_row["label"] == "Fouling of <i>membranes</i> & spacers"
    assert {
        "scheme": "doi",
        "value": "10.1016/j.memsci.2019.117761",
    } in work_row["identifiers"]
    assert json.loads(work_row["payload"]) == json.loads(
        work.model_dump_json(exclude_none=True)
    )
    assert person_row["kind"] == "person"
    assert person_row["label"] == "Josiah Carberry"
    assert json.loads(person_row["payload"]) == json.loads(
        person.model_dump_json(exclude_none=True)
    )


def test_exports_keep_identifiers_verbatim_and_authors_valid(make_record):
    records = [
        make_record(
            "datacite",
            "10.1000/a_b",
            same=["doi:10.1000/a_b"],
            title="Ranges &https://example.org/x risks",
            pages="10--20",
            venue=VenueRef(name="Journal of Tests", issns=["0376-7388"]),
            authors=[
                PersonRef(name="Silva", family="Silva"),
                PersonRef(name="Bo Chen", given="Bo", family="Chen"),
            ],
        )
    ]
    (work,) = fuse(records)
    assert isinstance(work, Work)

    item = to_csl_json(work)
    assert item["ISSN"] == "0376-7388"
    assert item["DOI"] == "10.1000/a_b"
    assert item["author"] == [
        {"family": "Silva"},
        {"family": "Chen", "given": "Bo"},
    ]

    entry = to_bibtex(work)
    assert "doi = {10.1000/a_b}" in entry
    assert "pages = {10--20}" in entry
    assert "title = {Ranges \\&https://example.org/x risks}" in entry


def test_keys_linking_finds_records_by_a_linked_pid(make_record):
    preprint = "arxiv:2001.00001"
    published = make_record(
        "crossref",
        "10.1234/pub",
        same=["doi:10.1234/pub"],
        links=[(LinkKind.VERSION, preprint)],
    )
    other = make_record("openalex", "W1", same=[preprint])
    with Store() as store:
        store.add_records([published, other])
        pid = Pid(scheme="arxiv", value="2001.00001")

        assert store.keys_linking(pid, kind=LinkKind.VERSION) == [
            ("crossref", EntityKind.WORK, "10.1234/pub")
        ]
        assert store.keys_linking(pid) == [
            ("crossref", EntityKind.WORK, "10.1234/pub"),
            ("openalex", EntityKind.WORK, "W1"),
        ]
        assert store.keys_linking(pid, entity=EntityKind.PERSON) == []
