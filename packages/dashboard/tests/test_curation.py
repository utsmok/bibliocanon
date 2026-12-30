"""The curation endpoints over a resolved work: dismissals, pins, policy, what-if, exports."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from bibliocanon import (
    EntityKind,
    Link,
    LinkKind,
    PersonFacts,
    Pid,
    SourceRecord,
    WorkFacts,
    fuse,
)

from .conftest import app_of, await_status

DOI = "10.1002/adma.201806590"
FIXTURES = Path(__file__).parents[2] / "bibliocanon" / "tests" / "fixtures" / "work"
CROSSREF_URL = re.compile(r"https://api\.crossref\.org/.*")
OPENALEX_URL = re.compile(r"https://api\.openalex\.org/.*")
RA_URL = re.compile(r"https://doi\.org/ra/.*")
PINNED_TITLE = "A curator's title"


def _fixture(path: str) -> dict:
    return json.loads((FIXTURES / path).read_text())


def _restrict_sources(client: TestClient) -> None:
    """Keep only Crossref and OpenAlex as work sources, so two mocks suffice."""
    response = client.put(
        "/api/settings/dashboard",
        json={"canon": {"sources": {"work": ["crossref", "openalex"]}}},
    )
    assert response.status_code == 200


def _mock_work_sources(mock: HTTPXMock, *, wrong_title: bool) -> None:
    """Mock the DOI agency lookup, Crossref, and OpenAlex."""
    openalex = _fixture("openalex/adma.201806590.json")
    if wrong_title:
        openalex["title"] = "A very different study of printed biofabrication systems"
        openalex["display_name"] = openalex["title"]
    mock.add_response(url=RA_URL, json=[], is_reusable=True)
    mock.add_response(
        url=CROSSREF_URL,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    mock.add_response(url=OPENALEX_URL, json={"results": [openalex]}, is_reusable=True)


def _resolve(client: TestClient, mock: HTTPXMock, *, wrong_title: bool) -> int:
    """Resolve one work and wait for the run to finish; return the run id."""
    _restrict_sources(client)
    _mock_work_sources(mock, wrong_title=wrong_title)
    started = client.post("/api/canon/resolve", json={"kind": "work", "ids": [DOI]})
    assert started.status_code == 200
    run_id = started.json()["canon_run_id"]
    await_status(client, run_id, "done")
    return run_id


def _entity(client: TestClient, run_id: int) -> dict:
    response = client.get(f"/api/canon/runs/{run_id}/entities/0")
    assert response.status_code == 200
    return response.json()


def _canonical_id(client: TestClient, run_id: int) -> str:
    return _entity(client, run_id)["canonical_id"]


def test_policy_view_lists_order_sources_and_licenses(client: TestClient) -> None:
    response = client.get("/api/canon/policy/work")
    assert response.status_code == 200
    policy = response.json()
    assert policy["kind"] == "work"
    assert policy["order"][0] == "crossref"
    by_name = {source["name"]: source for source in policy["sources"]}
    assert by_name["crossref"]["license"] is None
    assert by_name["openalex"]["license"] == "CC0-1.0"
    assert by_name["crossref"]["title"] == "Crossref"
    assert policy["comparison_only"] == []
    assert policy["allowed_licenses"] == []
    assert client.get("/api/canon/policy/junk").status_code == 422


def test_dismissal_hides_discrepancy_until_included(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    run_id = _resolve(client, httpx_mock, wrong_title=True)

    rows = client.get(f"/api/canon/runs/{run_id}/discrepancies").json()
    assert rows["dismissed_count"] == 0
    assert all(row["dismissed_by"] is None for row in rows["items"])
    title = next(row for row in rows["items"] if row["field"] == "title")
    assert title["level"] == "conflict"

    created = client.post(
        "/api/canon/dismissals",
        json={
            "kind": "work",
            "field": "title",
            "sources": ["crossref", "openalex"],
            "level": "conflict",
            "reason": "known_difference",
            "note": "aggregator wording",
        },
    )
    assert created.status_code == 200
    dismissal = created.json()
    assert dismissal["sources"] == ["crossref", "openalex"]
    assert dismissal["level"] == "conflict"

    listed = client.get("/api/canon/dismissals").json()
    assert [item["id"] for item in listed] == [dismissal["id"]]
    assert client.get("/api/canon/dismissals?kind=person").json() == []
    assert client.get("/api/canon/dismissals?kind=junk").status_code == 422

    hidden = client.get(f"/api/canon/runs/{run_id}/discrepancies").json()
    assert hidden["dismissed_count"] == 1
    assert all(row["field"] != "title" for row in hidden["items"])

    shown = client.get(
        f"/api/canon/runs/{run_id}/discrepancies?include_dismissed=true"
    ).json()
    assert shown["dismissed_count"] == 1
    dismissed = next(row for row in shown["items"] if row["field"] == "title")
    assert dismissed["dismissed_by"] == dismissal["id"]

    without = client.get(f"/api/canon/runs/{run_id}/discrepancies?format=csv").text
    with_rows = client.get(
        f"/api/canon/runs/{run_id}/discrepancies?format=csv&include_dismissed=true"
    ).text

    def csv_fields(text: str) -> list[str]:
        """The ``field`` column of a discrepancies CSV, one entry per record."""
        return [row[2] for row in list(csv.reader(io.StringIO(text)))[1:]]

    assert "title" not in csv_fields(without)
    assert "title" in csv_fields(with_rows)

    assert client.delete(f"/api/canon/dismissals/{dismissal['id']}").status_code == 204
    restored = client.get(f"/api/canon/runs/{run_id}/discrepancies").json()
    assert restored["dismissed_count"] == 0
    assert any(row["field"] == "title" for row in restored["items"])
    assert client.delete(f"/api/canon/dismissals/{dismissal['id']}").status_code == 404


def test_dismissal_without_sources_matches_any_pair(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    run_id = _resolve(client, httpx_mock, wrong_title=True)
    created = client.post(
        "/api/canon/dismissals",
        json={
            "kind": "work",
            "field": "title",
            "level": "conflict",
            "reason": "not_relevant",
        },
    )
    assert created.status_code == 200
    assert created.json()["sources"] == []

    rows = client.get(f"/api/canon/runs/{run_id}/discrepancies").json()
    assert rows["dismissed_count"] == 1
    assert all(row["field"] != "title" for row in rows["items"])


def test_pin_sets_value_and_clears_again(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    run_id = _resolve(client, httpx_mock, wrong_title=True)
    canonical_id = _canonical_id(client, run_id)

    before = _entity(client, run_id)
    title = next(field for field in before["fields"] if field["name"] == "title")
    assert title["pinned"] is False
    assert title["pin_id"] is None
    assert title["chosen"] == ["crossref"]

    created = client.post(
        "/api/canon/pins",
        json={
            "kind": "work",
            "canonical_id": canonical_id,
            "field": "title",
            "value": PINNED_TITLE,
            "note": "checked against the publisher page",
        },
    )
    assert created.status_code == 200
    pin = created.json()

    after = _entity(client, run_id)
    title = next(field for field in after["fields"] if field["name"] == "title")
    assert title["pinned"] is True
    assert title["pin_id"] == pin["id"]
    assert title["value"] == PINNED_TITLE
    assert title["chosen"] == ["curator"]
    assert after["entity"]["title"] == PINNED_TITLE
    detail = client.get(f"/api/canon/runs/{run_id}").json()
    assert detail["entities"][0]["label"] == PINNED_TITLE

    assert client.delete(f"/api/canon/pins/{pin['id']}").status_code == 204
    assert client.get("/api/canon/pins").json() == []
    restored = _entity(client, run_id)
    title = next(field for field in restored["fields"] if field["name"] == "title")
    assert title["pinned"] is False
    assert title["value"] == before["entity"]["title"]


def test_pin_rejects_unknown_field_and_bad_value(client: TestClient) -> None:
    bad_field = client.post(
        "/api/canon/pins",
        json={"kind": "work", "canonical_id": "urn:x", "field": "nope", "value": "x"},
    )
    assert bad_field.status_code == 422
    bad_value = client.post(
        "/api/canon/pins",
        json={"kind": "work", "canonical_id": "urn:x", "field": "title", "value": 42},
    )
    assert bad_value.status_code == 422


def test_pin_from_source_without_value_is_skipped(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    run_id = _resolve(client, httpx_mock, wrong_title=True)
    created = client.post(
        "/api/canon/pins",
        json={
            "kind": "work",
            "canonical_id": _canonical_id(client, run_id),
            "field": "title",
            "source": "wikidata",
        },
    )
    assert created.status_code == 200
    entity = _entity(client, run_id)
    title = next(field for field in entity["fields"] if field["name"] == "title")
    assert title["pinned"] is False
    assert title["pin_id"] is None


def test_what_if_reports_changed_fields(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    run_id = _resolve(client, httpx_mock, wrong_title=True)

    unchanged = client.post(
        f"/api/canon/runs/{run_id}/what-if", json={"policy": {}}
    ).json()
    assert unchanged["changes"] == []
    assert unchanged["entity_count"] == 1
    assert unchanged["changed_entities"] == 0

    reversed_order = client.post(
        f"/api/canon/runs/{run_id}/what-if",
        json={"policy": {"kinds": {"work": ["openalex", "crossref"]}}},
    ).json()
    assert reversed_order["entity_count"] == 1
    assert reversed_order["changed_entities"] == 1
    title = next(
        change for change in reversed_order["changes"] if change["field"] == "title"
    )
    assert title["after"] == "A very different study of printed biofabrication systems"
    assert title["before_sources"] == ["crossref"]
    assert title["after_sources"] == ["openalex"]

    assert (
        client.post("/api/canon/runs/999/what-if", json={"policy": {}}).status_code
        == 404
    )


def test_run_export_formats_and_downloads(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    run_id = _resolve(client, httpx_mock, wrong_title=False)
    canonical_id = _canonical_id(client, run_id)

    bib = client.get(f"/api/canon/runs/{run_id}/export?format=bibtex")
    assert bib.status_code == 200
    assert bib.headers["content-type"] == "application/x-bibtex"
    assert (
        bib.headers["content-disposition"] == f"attachment; filename=run-{run_id}.bib"
    )
    assert bib.text.startswith("@")

    csl = client.get(f"/api/canon/runs/{run_id}/export?format=csl")
    assert csl.status_code == 200
    assert csl.headers["content-type"] == "application/vnd.citationstyles.csl+json"
    assert (
        csl.headers["content-disposition"] == f"attachment; filename=run-{run_id}.json"
    )
    assert json.loads(csl.text)[0]["id"] == canonical_id

    skg = client.get(f"/api/canon/runs/{run_id}/export")
    assert skg.status_code == 200
    assert skg.headers["content-type"] == "application/ld+json"
    assert (
        skg.headers["content-disposition"]
        == f"attachment; filename=run-{run_id}.jsonld"
    )
    document = json.loads(skg.text)
    assert document["@graph"][0]["local_identifier"] == canonical_id

    entity = client.get(f"/api/canon/runs/{run_id}/entities/0/export?format=skg-if")
    assert entity.status_code == 200
    assert (
        entity.headers["content-disposition"]
        == f"attachment; filename=run-{run_id}-entity-0.jsonld"
    )
    assert client.get(f"/api/canon/runs/{run_id}/export?format=junk").status_code == 422


def test_bibtex_export_needs_a_work_run(client: TestClient) -> None:
    canon = app_of(client).state.canon
    run_id = canon._start_run("harvest", "harvest", "an endpoint", "{}")
    canon._store_result(run_id, [])

    assert (
        client.get(f"/api/canon/runs/{run_id}/export?format=bibtex").status_code == 422
    )
    assert client.get(f"/api/canon/runs/{run_id}/export?format=csl").status_code == 422
    empty = client.get(f"/api/canon/runs/{run_id}/export")
    assert empty.status_code == 200
    assert json.loads(empty.text)["@graph"] == []


def test_export_applies_pins(client: TestClient, httpx_mock: HTTPXMock) -> None:
    run_id = _resolve(client, httpx_mock, wrong_title=False)
    created = client.post(
        "/api/canon/pins",
        json={
            "kind": "work",
            "canonical_id": _canonical_id(client, run_id),
            "field": "title",
            "value": PINNED_TITLE,
        },
    )
    assert created.status_code == 200

    bib = client.get(f"/api/canon/runs/{run_id}/export?format=bibtex")
    assert PINNED_TITLE in bib.text
    skg = client.get(f"/api/canon/runs/{run_id}/export")
    graph = json.loads(skg.text)["@graph"]
    assert any(PINNED_TITLE in langs for langs in graph[0]["titles"].values())


def test_what_if_empty_run_short_circuits(client: TestClient) -> None:
    canon = app_of(client).state.canon
    run_id = canon._start_run("harvest", "harvest", "an endpoint", "{}")
    canon._store_result(run_id, [])

    calls: list[tuple[object, object]] = []
    original_what_if = canon.store.what_if

    def spy_what_if(policy, kind=None, canonical_ids=None):
        calls.append((kind, canonical_ids))
        return original_what_if(policy, kind, canonical_ids)

    canon.store.what_if = spy_what_if
    try:
        response = client.post(
            f"/api/canon/runs/{run_id}/what-if",
            json={"policy": {"kinds": {"work": ["openalex", "crossref"]}}},
        )
    finally:
        canon.store.what_if = original_what_if

    assert response.status_code == 200
    assert response.json() == {
        "changes": [],
        "entity_count": 0,
        "changed_entities": 0,
    }
    assert calls == []


def test_what_if_harvest_run_scopes_by_entity_kind(client: TestClient) -> None:
    now = datetime(2026, 12, 11, tzinfo=UTC)
    work_records = [
        SourceRecord(
            source="crossref",
            record_id="cr-h1",
            fetched_at=now,
            links=[Link(kind=LinkKind.SAME, pid=Pid(scheme="doi", value="10.1/h1"))],
            facts=WorkFacts(title="Crossref Harvest Title"),
        ),
        SourceRecord(
            source="openalex",
            record_id="W-h1",
            fetched_at=now,
            links=[Link(kind=LinkKind.SAME, pid=Pid(scheme="doi", value="10.1/h1"))],
            facts=WorkFacts(title="OpenAlex Harvest Title"),
        ),
    ]
    person_records = [
        SourceRecord(
            source="orcid",
            record_id="0000-0001-0000-0001",
            fetched_at=now,
            links=[
                Link(
                    kind=LinkKind.SAME,
                    pid=Pid(scheme="orcid", value="0000-0001-0000-0001"),
                )
            ],
            facts=PersonFacts(name="Orcid Name"),
        ),
        SourceRecord(
            source="openalex",
            record_id="A-h1",
            fetched_at=now,
            links=[
                Link(
                    kind=LinkKind.SAME,
                    pid=Pid(scheme="orcid", value="0000-0001-0000-0001"),
                )
            ],
            facts=PersonFacts(name="OpenAlex Name"),
        ),
    ]
    canon = app_of(client).state.canon
    canon.store.add_records(work_records + person_records)
    entities = fuse(work_records + person_records)
    run_id = canon._start_run("harvest", "harvest", "https://example.org/oai", "{}")
    canon._store_result(
        run_id,
        [
            {
                "query": None,
                "entity": entity.model_dump(mode="json"),
                "sources_answered": list(entity.records),
                "failures": [],
                "asks": [],
            }
            for entity in entities
        ],
    )

    calls: list[tuple[EntityKind | None, list[str] | None]] = []
    original_what_if = canon.store.what_if

    def spy_what_if(policy, kind=None, canonical_ids=None):
        calls.append((kind, list(canonical_ids) if canonical_ids is not None else None))
        return original_what_if(policy, kind, canonical_ids)

    canon.store.what_if = spy_what_if
    try:
        response = client.post(
            f"/api/canon/runs/{run_id}/what-if",
            json={
                "policy": {
                    "kinds": {
                        "work": ["openalex", "crossref"],
                        "person": ["openalex", "orcid"],
                    }
                }
            },
        )
    finally:
        canon.store.what_if = original_what_if

    assert response.status_code == 200
    body = response.json()
    assert body["entity_count"] == 2
    assert body["changed_entities"] == 2
    assert {(c["canonical_id"], c["field"], c["after"]) for c in body["changes"]} == {
        ("urn:biblio:work:doi:10.1/h1", "title", "OpenAlex Harvest Title"),
        (
            "urn:biblio:person:orcid:0000-0001-0000-0001",
            "name",
            "OpenAlex Name",
        ),
    }
    assert all(kind is not None for kind, _ in calls)
    assert dict(calls) == {
        EntityKind.WORK: ["urn:biblio:work:doi:10.1/h1"],
        EntityKind.PERSON: ["urn:biblio:person:orcid:0000-0001-0000-0001"],
    }
