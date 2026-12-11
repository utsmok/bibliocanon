from datetime import UTC, datetime

import httpx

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


def test_exports(make_record):
    (work,) = fuse(_records(make_record))
    assert isinstance(work, Work)

    assert to_csl_json(work) == {
        "id": "urn:biblio:work:doi:10.1016/j.memsci.2019.117761",
        "type": "article-journal",
        "title": "Fouling of <i>membranes</i> & spacers",
        "container-title": "Journal of Membrane Science",
        "ISSN": ["0376-7388"],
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
