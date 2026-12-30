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


def test_add_ask_can_batch_commits():
    asked_at = datetime(2026, 12, 11, tzinfo=UTC)
    with Store() as store:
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
        store.commit()
        assert store.stats()["asks"] == 2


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


def test_latest_asks_batch_edge_cases_and_chunking():
    asked_early = datetime(2026, 12, 10, tzinfo=UTC)
    asked_late = datetime(2026, 12, 11, tzinfo=UTC)
    with Store() as store:
        selects: list[str] = []

        def trace(sql: str) -> None:
            if sql.lstrip().upper().startswith("SELECT"):
                selects.append(sql)

        store._db.set_trace_callback(trace)
        assert store.latest_asks("crossref", [], entity="work") == {}
        assert store.latest_asks("crossref", (p for p in ()), entity="work") == {}
        assert selects == []
        store._db.set_trace_callback(None)

        p1 = Pid(scheme="doi", value="10.1/a")
        p2 = Pid(scheme="doi", value="10.1/b")
        missing = Pid(scheme="doi", value="10.1/missing")

        # Multiple ask rows for p1: highest id wins.
        store.add_ask(
            source="crossref",
            entity="work",
            scheme=p1.scheme,
            value=p1.value,
            outcome="not_found",
            record_keys=[],
            response_ids=[],
            asked_at=asked_early,
        )
        newest_id = store.add_ask(
            source="crossref",
            entity="work",
            scheme=p1.scheme,
            value=p1.value,
            outcome="found",
            record_keys=[("crossref", "work", "10.1/a")],
            response_ids=[1],
            asked_at=asked_late,
        )
        # Different entity and different source must stay isolated.
        store.add_ask(
            source="crossref",
            entity="project",
            scheme=p1.scheme,
            value=p1.value,
            outcome="not_found",
            record_keys=[],
            response_ids=[],
            asked_at=asked_late,
        )
        store.add_ask(
            source="openalex",
            entity="work",
            scheme=p2.scheme,
            value=p2.value,
            outcome="found",
            record_keys=[("openalex", "work", "W2")],
            response_ids=[],
            asked_at=asked_late,
        )
        store.add_ask(
            source="crossref",
            entity="work",
            scheme=p2.scheme,
            value=p2.value,
            outcome="not_found",
            record_keys=[],
            response_ids=[],
            asked_at=asked_late,
        )

        # Missing PIDs are omitted; duplicate PIDs are deduplicated.
        result = store.latest_asks("crossref", [p1, missing, p2, p1], entity="work")
        assert set(result) == {p1, p2}
        assert result[p1].id == newest_id
        assert result[p1].outcome == "found"
        assert result[p1].entity == "work"
        assert result[p2].outcome == "not_found"
        assert result[p2].source == "crossref"

        # Entity isolation check.
        project_result = store.latest_asks("crossref", [p1, p2], entity="project")
        assert list(project_result) == [p1]
        assert project_result[p1].entity == "project"

        # Large batch exceeding one chunk (450 PIDs > 400 chunk size).
        large_pids = [Pid(scheme="doi", value=f"10.9999/batch.{i}") for i in range(450)]
        with store.transaction():
            for pid in large_pids:
                store.add_ask(
                    source="crossref",
                    entity="work",
                    scheme=pid.scheme,
                    value=pid.value,
                    outcome="found",
                    record_keys=[("crossref", "work", pid.value)],
                    response_ids=[],
                    asked_at=asked_late,
                    commit=False,
                )
        selects.clear()
        store._db.set_trace_callback(trace)
        batch = store.latest_asks("crossref", large_pids, entity="work")
        store._db.set_trace_callback(None)
        assert len(batch) == 450
        assert len(selects) == 2


def test_records_by_keys_batch_edge_cases_and_chunking(make_record):
    with Store() as store:
        selects: list[str] = []

        def trace(sql: str) -> None:
            if sql.lstrip().upper().startswith("SELECT"):
                selects.append(sql)

        store._db.set_trace_callback(trace)
        assert store.records_by_keys([]) == []
        assert store.records_by_keys(k for k in ()) == []
        assert selects == []
        store._db.set_trace_callback(None)

        r1 = make_record(
            "crossref",
            "rec-1",
            same=["doi:10.1234/z", "doi:10.1234/a"],
            links=[
                (LinkKind.PART, "doi:10.1234/part-2"),
                (LinkKind.VERSION, "arxiv:2001.00001"),
            ],
            title="First",
        )
        r2 = make_record(
            "openalex",
            "rec-2",
            same=["doi:10.1234/b"],
            title="Second",
        )
        # Same source and record_id as r1, but a different entity kind.
        person_same_id = SourceRecord(
            source="crossref",
            record_id="rec-1",
            fetched_at=datetime(2026, 12, 11, tzinfo=UTC),
            links=[
                Link(
                    kind=LinkKind.SAME,
                    pid=Pid(scheme="orcid", value="0000-0002-1825-0097"),
                )
            ],
            facts=PersonFacts(name="Ada Lovelace"),
        )
        store.add_records([r1, r2, person_same_id])

        k1 = ("crossref", EntityKind.WORK, "rec-1")
        k2 = ("openalex", EntityKind.WORK, "rec-2")
        k_person = ("crossref", EntityKind.PERSON, "rec-1")
        k_missing = ("datacite", EntityKind.WORK, "nope")

        # Preserves input order, skips missing keys, preserves duplicates & entity isolation.
        loaded = store.records_by_keys([k2, k_missing, k1, k_person, k2])
        assert loaded == [r2, r1, person_same_id, r2]
        # Preserves link rowid insertion order.
        assert loaded[1].links == r1.links

        # Large batch exceeding one chunk (350 keys > 300 chunk size).
        large_records = [
            make_record(
                "crossref",
                f"bulk-{i:04d}",
                same=[f"doi:10.5555/bulk.{i:04d}"],
                title=f"Bulk {i}",
            )
            for i in range(350)
        ]
        store.add_records(large_records)
        large_keys = [
            ("crossref", EntityKind.WORK, f"bulk-{i:04d}") for i in reversed(range(350))
        ]
        selects.clear()
        store._db.set_trace_callback(trace)
        bulk_loaded = store.records_by_keys(large_keys)
        store._db.set_trace_callback(None)
        assert [r.record_id for r in bulk_loaded] == [
            f"bulk-{i:04d}" for i in reversed(range(350))
        ]
        # 2 chunks * 2 queries (records + links) = 4 SELECTs.
        assert len(selects) == 4


def test_batched_queries_use_expected_sqlite_indexes():
    with Store() as store:
        asks_plan = "\n".join(
            row[3]
            for row in store._db.execute(
                "EXPLAIN QUERY PLAN"
                " SELECT id, source, entity, scheme, value, outcome,"
                " record_keys, response_ids, failures, asked_at, identifier_used"
                " FROM asks WHERE id IN ("
                "SELECT MAX(id) FROM asks"
                " WHERE source = ? AND entity = ?"
                " AND (scheme, value) IN (VALUES (?, ?), (?, ?))"
                " GROUP BY scheme, value)",
                ("crossref", "work", "doi", "10.1/a", "doi", "10.1/b"),
            )
        )
        assert "COVERING INDEX asks_lookup" in asks_plan

        records_plan = "\n".join(
            row[3]
            for row in store._db.execute(
                "EXPLAIN QUERY PLAN"
                " SELECT source, entity, record_id, response_id, fetched_at, facts"
                " FROM records"
                " WHERE (source, entity, record_id) IN (VALUES (?, ?, ?), (?, ?, ?))",
                ("crossref", "work", "r1", "openalex", "work", "r2"),
            )
        )
        assert "sqlite_autoindex_records_1" in records_plan

        links_plan = "\n".join(
            row[3]
            for row in store._db.execute(
                "EXPLAIN QUERY PLAN"
                " SELECT source, entity, record_id, kind, scheme, value, relation"
                " FROM links"
                " WHERE (source, entity, record_id) IN (VALUES (?, ?, ?), (?, ?, ?))"
                " ORDER BY rowid",
                ("crossref", "work", "r1", "openalex", "work", "r2"),
            )
        )
        assert "INDEX links_record" in links_plan
