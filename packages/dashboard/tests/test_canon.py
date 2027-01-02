"""The canon endpoints over a resolved work: SSE, entity view, cache reuse."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from bibliocanon.model import EntityKind
from bibliocanon.rules import DEFAULT_ORDER

from .conftest import app_of, await_status

DOI = "10.1002/adma.201806590"
FIXTURES = Path(__file__).parents[2] / "bibliocanon" / "tests" / "fixtures" / "work"
CROSSREF_URL = re.compile(r"https://api\.crossref\.org/.*")
OPENALEX_URL = re.compile(r"https://api\.openalex\.org/.*")
RA_URL = re.compile(r"https://doi\.org/ra/.*")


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


def _resolve(
    client: TestClient, mock: HTTPXMock, *, wrong_title: bool
) -> tuple[str, int]:
    """Start one resolve job and follow its SSE stream until done."""
    _restrict_sources(client)
    _mock_work_sources(mock, wrong_title=wrong_title)
    started = client.post(
        "/api/canon/resolve", json={"kind": "work", "ids": [DOI]}
    ).json()
    assert set(started) == {"job_id", "canon_run_id"}
    job_id, run_id = started["job_id"], started["canon_run_id"]
    with client.stream("GET", f"/api/jobs/{job_id}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [line for line in response.iter_lines() if line]
    text = "\n".join(events)
    assert "event: progress" in text
    assert "event: ask" in text
    assert "event: done" in text
    assert f'"canon_run_id": {run_id}' in text.replace(", ", ",")
    # A late subscriber replays every event, then the stream ends.
    replay = client.get(f"/api/jobs/{job_id}/events").text
    assert "event: done" in replay
    return job_id, run_id


def test_resolve_entity_view_and_cache_reuse(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    _, run_id = _resolve(client, httpx_mock, wrong_title=True)

    await_status(client, run_id, "done")
    detail = client.get(f"/api/canon/runs/{run_id}").json()
    assert detail["kind"] == "work"
    assert detail["label"] == DOI
    [row] = detail["entities"]
    assert row["index"] == 0
    assert row["canonical_id"] == f"urn:biblio:work:doi:{DOI}"
    assert row["conflicts"] >= 1
    assert set(detail["sources"]) == {"crossref", "openalex"}
    assert detail["agreement"] and detail["coverage"]

    view = client.get(f"/api/canon/runs/{run_id}/entities/0").json()
    assert view["query"] == f"doi:{DOI}"
    fields = {field["name"]: field for field in view["fields"]}
    assert set(fields) >= {
        "title",
        "issued",
        "authors",
        "topics",
        "retracted",
        "source_type",
    }

    title = fields["title"]
    assert title["chosen"] == ["crossref"]
    assert title["conflict"] == "conflict"
    assert title["dissent"] == ["openalex"]
    assert title["values"]["openalex"].startswith("A very different study")
    assert title["fix_at"]["openalex"]["url"]
    assert title["rule"]["order"] == list(DEFAULT_ORDER[EntityKind.WORK])

    topics_field = fields["topics"]
    assert list(topics_field["values"]) == ["openalex"]
    assert topics_field["silent"] == ["crossref"]
    assert topics_field["description"]  # from the field's attribute docstring
    assert topics_field["items"] and topics_field["items"][0]["sources"] == ["openalex"]

    authors = fields["authors"]
    assert authors["items"]
    assert all(item["sources"] for item in authors["items"])

    assert fields["retracted"]["empty"] is False
    assert fields["retracted"]["value"] is False
    assert fields["subtitle"]["empty"] is True
    assert fields["subtitle"]["silent"] == ["crossref", "openalex"]

    assert view["identifiers"][0] == {
        "scheme": "doi",
        "value": DOI,
        "url": f"https://doi.org/{DOI}",
    }
    assert any(join["pid"] == f"doi:{DOI}" for join in view["joins"])
    sources = {source["source"]: source for source in view["sources"]}
    assert sources["crossref"]["title"] == "Crossref"
    assert sources["crossref"]["record_ids"] == [DOI]
    assert sources["crossref"]["record_url"] == f"https://doi.org/{DOI}"
    assert sources["crossref"]["docs_url"]
    assert sources["crossref"]["fetched_at"] and sources["crossref"]["response_id"]
    assert sources["crossref"]["cached"] is False
    asks = view["asks"]
    assert asks
    assert {ask["source"] for ask in asks} == {"crossref", "openalex"}
    assert all(ask["round"] >= 1 for ask in asks)
    assert all(ask["cached"] is False for ask in asks)
    assert view["entity"]["provenance"]["title"]["chosen"] == ["crossref"]

    discrepancies = client.get(f"/api/canon/runs/{run_id}/discrepancies").json()
    assert discrepancies["dismissed_count"] == 0
    conflict = [row for row in discrepancies["items"] if row["field"] == "title"]
    assert conflict and conflict[0]["level"] == "conflict"
    assert conflict[0]["dissent"] == ["openalex"]
    assert conflict[0]["fix_at"]["openalex"]["who"]

    csv = client.get(f"/api/canon/runs/{run_id}/discrepancies?format=csv").text
    lines = csv.splitlines()
    assert lines[0] == "kind,canonical_id,field,level,source,value,chosen,fix_at"
    assert any(
        "title" in line and "conflict" in line and "openalex" in line
        for line in lines[1:]
    )

    markdown = client.get(f"/api/canon/runs/{run_id}/discrepancies?format=md").text
    assert "title (conflict)" in markdown

    rules = client.get("/api/canon/rules/work").json()
    assert {rule["field"] for rule in rules} >= {
        "title",
        "subtitle",
        "issued",
        "authors",
        "topics",
        "locations",
        "retracted",
    }
    assert rules[0]["description"]

    overview = client.get("/api/canon/sources").json()
    assert overview["work"]["available"]
    assert overview["work"]["defaults"][0] == DEFAULT_ORDER[EntityKind.WORK][0]

    record = client.get(f"/api/canon/records/crossref/work/{DOI}").json()
    assert record["record_id"] == DOI
    assert record["payload"]["message"]["items"][0]["DOI"] == DOI
    assert record["facts"]["title"]
    assert record["response"]["status"] == 200

    assert client.get(f"/api/canon/runs/{run_id}/entities/7").status_code == 404
    assert client.get("/api/canon/rules/junk").status_code == 422


def test_record_links_its_raw_response(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    _, run_id = _resolve(client, httpx_mock, wrong_title=False)
    await_status(client, run_id, "done")
    record = client.get(f"/api/canon/records/crossref/work/{DOI}").json()
    body_url = record["response"]["body_url"]
    assert body_url.startswith("/api/canon/responses/")
    body = client.get(body_url)
    assert body.headers["content-type"] == "application/octet-stream"
    assert DOI in body.text
    assert client.get("/api/canon/responses/999999").status_code == 404


def test_second_resolve_reuses_stored_answers(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    _resolve(client, httpx_mock, wrong_title=False)
    _restrict_sources(client)
    httpx_mock.reset()
    # A fully cached resolve makes no request at all: the DOI agency lookup
    # only runs when some source still has uncached identifiers to ask.
    started = client.post(
        "/api/canon/resolve", json={"kind": "work", "ids": [DOI]}
    ).json()
    await_status(client, started["canon_run_id"], "done")
    view = client.get(f"/api/canon/runs/{started['canon_run_id']}/entities/0").json()
    assert view["asks"]
    assert all(ask["cached"] for ask in view["asks"])
    sources = {source["source"]: source for source in view["sources"]}
    assert all(source["cached"] for source in sources.values())
    assert httpx_mock.get_requests() == []

    # Deleting the run removes it from history and its detail returns 404.
    deleted = client.delete(f"/api/canon/runs/{started['canon_run_id']}")
    assert deleted.status_code == 204
    detail = client.get(f"/api/canon/runs/{started['canon_run_id']}")
    assert detail.status_code == 404
    again = client.delete(f"/api/canon/runs/{started['canon_run_id']}")
    assert again.status_code == 404


def test_pooled_clients_reused_across_jobs(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    """Two canon jobs borrow the same pool clients, which stay open after a job."""
    pool = app_of(client).state.services.pool
    names = ("crossref", "openalex", "doi")
    _resolve(client, httpx_mock, wrong_title=False)
    assert client.portal is not None
    borrowed = {name: client.portal.call(pool.get, name) for name in names}
    requests_after_first = len(httpx_mock.get_requests())

    ra_before = len(httpx_mock.get_requests(url=RA_URL))
    started = client.post(
        "/api/canon/resolve", json={"kind": "work", "ids": [DOI], "refresh": True}
    ).json()
    await_status(client, started["canon_run_id"], "done")
    assert len(httpx_mock.get_requests()) > requests_after_first
    # A pooled DOI client closed after the first job would skip this lookup.
    assert len(httpx_mock.get_requests(url=RA_URL)) > ra_before
    # A client closed after the first job would fail every request here.
    view = client.get(f"/api/canon/runs/{started['canon_run_id']}/entities/0").json()
    assert view["failures"] == []
    for name, was in borrowed.items():
        assert client.portal.call(pool.get, name) is was


def test_records_search_pagination_and_aggregates(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    _, run_id = _resolve(client, httpx_mock, wrong_title=True)
    await_status(client, run_id, "done")

    # BC-49: run_detail pagination preserves full-run stats.
    full = client.get(f"/api/canon/runs/{run_id}").json()
    assert full["offset"] == 0
    assert full["limit"] is None
    paged = client.get(f"/api/canon/runs/{run_id}?limit=1&offset=0").json()
    assert paged["offset"] == 0
    assert paged["limit"] == 1
    assert paged["entity_count"] == full["entity_count"]
    assert paged["agreement"] == full["agreement"]
    assert paged["coverage"] == full["coverage"]
    assert paged["sources"] == full["sources"]
    assert len(paged["entities"]) == 1

    past_end = client.get(f"/api/canon/runs/{run_id}?limit=1&offset=5").json()
    assert past_end["entities"] == []
    assert past_end["entity_count"] == full["entity_count"]

    # BC-48: GET /api/canon/records supports filtering and pagination.
    all_records = client.get("/api/canon/records").json()
    assert all_records["total"] >= 2
    assert len(all_records["items"]) == all_records["total"]

    filtered = client.get("/api/canon/records?source=crossref&kind=work").json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["source"] == "crossref"
    assert filtered["items"][0]["label"]

    by_pid = client.get(f"/api/canon/records?pid=doi:{DOI}").json()
    assert by_pid["total"] >= 1

    by_q = client.get("/api/canon/records?q=adma.201806590").json()
    assert by_q["total"] >= 1

    limited = client.get("/api/canon/records?limit=1&offset=0").json()
    assert limited["limit"] == 1
    assert limited["offset"] == 0
    assert len(limited["items"]) == 1
    assert limited["total"] == all_records["total"]

    assert client.get("/api/canon/records?kind=junk").status_code == 422

    # BC-79: GET /api/canon/aggregates reads canon.sqlite via DuckDB.
    client.post(
        "/api/canon/dismissals",
        json={
            "kind": "work",
            "field": "title",
            "sources": ["crossref", "openalex"],
            "level": "conflict",
            "reason": "known_difference",
        },
    )
    client.post(
        "/api/canon/pins",
        json={
            "kind": "work",
            "canonical_id": f"urn:biblio:work:doi:{DOI}",
            "field": "title",
            "source": "crossref",
        },
    )
    agg = client.get("/api/canon/aggregates").json()
    assert agg["total_records"] >= 2
    assert agg["total_asks"] >= 2
    assert agg["total_dismissals"] == 1
    assert agg["total_pins"] == 1
    by_source = {row["source"]: row for row in agg["sources"]}
    assert by_source["crossref"]["records"] >= 1
    assert by_source["crossref"]["asks"] >= 1
    assert by_source["crossref"]["dismissals"] == 1
    assert by_source["crossref"]["pins"] == 1
    assert by_source["openalex"]["dismissals"] == 1


def test_canon_runs_retention_and_clear_compacts(client: TestClient) -> None:
    canon = app_of(client).state.canon
    for idx in range(5):
        run_id = canon._start_run("work", "resolve", f"run-{idx}", "{}")
        canon._store_result(run_id, [])
    removed = canon._prune_runs(max_rows=2, max_age_days=90, max_bytes=1024 * 1024)
    assert removed == 3
    remaining = client.get("/api/canon/runs").json()
    assert len(remaining) == 2

    # Clearing the canon store removes the stored source answers.
    request = httpx.Request("GET", "https://example.org/works/1")
    response_id = canon.store.add_response(
        "openalex", httpx.Response(200, content=b"{}", request=request)
    )
    assert canon.canon_clear(None, None) >= 1
    assert client.get(f"/api/canon/responses/{response_id}").status_code == 404


def test_http_cache_hit_marks_source_cached(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    """A stale store asks again; answers from the HTTP cache still count as cached."""
    _resolve(client, httpx_mock, wrong_title=False)
    sent = len(httpx_mock.get_requests())
    saved = client.put(
        "/api/settings/dashboard",
        json={
            "canon": {
                "max_age_hours": 1e-9,
                "sources": {"work": ["crossref", "openalex"]},
            }
        },
    )
    assert saved.status_code == 200
    started = client.post(
        "/api/canon/resolve", json={"kind": "work", "ids": [DOI]}
    ).json()
    await_status(client, started["canon_run_id"], "done")

    assert len(httpx_mock.get_requests()) == sent
    view = client.get(f"/api/canon/runs/{started['canon_run_id']}/entities/0").json()
    assert view["asks"]
    assert not any(ask["cached"] for ask in view["asks"])
    assert view["sources"]
    assert all(source["cached"] for source in view["sources"])


def test_entity_view_classes_a_failure_stored_before_classes_existed(
    client: TestClient, httpx_mock: HTTPXMock
) -> None:
    """A stored run keeps failures as written; the entity view adds the class."""
    _resolve(client, httpx_mock, wrong_title=False)
    canon = app_of(client).state.canon
    row = canon._run_row(client.get("/api/canon/runs").json()[0]["id"])
    resolutions = canon._resolutions(row)
    old = {
        "source": "openalex",
        "error_type": "AuthError",
        "message": "Key rejected.",
        "retryable": False,
    }
    resolutions[0]["failures"] = [old]
    resolutions[0]["asks"][0]["failures"] = [old]
    canon._store_result(row["id"], resolutions)

    view = client.get(f"/api/canon/runs/{row['id']}/entities/0").json()
    for failure in view["failures"] + view["asks"][0]["failures"]:
        assert failure["failure_class"] == "auth"
        assert failure["owner"] == "you"
        assert failure["next_action"]
