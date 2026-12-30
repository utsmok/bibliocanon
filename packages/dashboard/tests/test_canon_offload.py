"""Tests that dashboard resolve/harvest offload SQLite writes and serialization."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pytest_httpx import HTTPXMock

from bibliofabric_dashboard.jobs import Job

from .conftest import app_of, await_status

DOI = "10.1002/adma.201806590"
FIXTURES = Path(__file__).parents[2] / "bibliocanon" / "tests" / "fixtures" / "work"
OAI_FIXTURES = FIXTURES / "oai"
CROSSREF_URL = re.compile(r"https://api\.crossref\.org/.*")
OPENALEX_URL = re.compile(r"https://api\.openalex\.org/.*")
RA_URL = re.compile(r"https://doi\.org/ra/.*")


def _fixture(path: str) -> dict[str, Any]:
    return json.loads((FIXTURES / path).read_text())


def test_post_resolve_offloads_start_run_and_keeps_job_emit_on_event_loop(
    client: TestClient, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """post_resolve runs _start_run on a worker thread and Job.emit on the loop."""
    assert (
        client.put(
            "/api/settings/dashboard",
            json={"canon": {"sources": {"work": ["crossref", "openalex"]}}},
        ).status_code
        == 200
    )
    httpx_mock.add_response(url=RA_URL, json=[], is_reusable=True)
    httpx_mock.add_response(
        url=CROSSREF_URL,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=OPENALEX_URL,
        json={"results": [_fixture("openalex/adma.201806590.json")]},
        is_reusable=True,
    )

    canon_svc = app_of(client).state.canon
    create_threads: list[int] = []
    start_run_threads: list[int] = []
    emit_threads: list[int] = []
    store_result_threads: list[int] = []

    orig_create = canon_svc.jobs.create
    orig_start_run = canon_svc._start_run
    orig_emit = Job.emit
    orig_store_result = canon_svc._store_result

    def tracked_create(label: str) -> Job:
        create_threads.append(threading.get_ident())
        return orig_create(label)

    def tracked_start_run(*args: Any, **kwargs: Any) -> int:
        start_run_threads.append(threading.get_ident())
        return orig_start_run(*args, **kwargs)

    def tracked_emit(self: Job, name: str, data: dict[str, Any]) -> None:
        emit_threads.append(threading.get_ident())
        orig_emit(self, name, data)

    def tracked_store_result(*args: Any, **kwargs: Any) -> None:
        store_result_threads.append(threading.get_ident())
        orig_store_result(*args, **kwargs)

    monkeypatch.setattr(canon_svc.jobs, "create", tracked_create)
    monkeypatch.setattr(canon_svc, "_start_run", tracked_start_run)
    monkeypatch.setattr(Job, "emit", tracked_emit)
    monkeypatch.setattr(canon_svc, "_store_result", tracked_store_result)

    response = client.post("/api/canon/resolve", json={"kind": "work", "ids": [DOI]})
    assert response.status_code == 200
    started = response.json()
    run_id = started["canon_run_id"]
    await_status(client, run_id, "done")

    assert len(create_threads) == 1
    loop_thread = create_threads[0]
    assert start_run_threads and all(tid != loop_thread for tid in start_run_threads)
    assert store_result_threads and all(
        tid != loop_thread for tid in store_result_threads
    )
    assert emit_threads and all(tid == loop_thread for tid in emit_threads)


def test_post_harvest_offloads_start_run_and_keeps_job_emit_on_event_loop(
    client: TestClient, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """post_harvest runs _start_run on a worker thread and Job.emit on the loop."""
    endpoint = "https://repo.example.org/oai"
    identify_xml = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page_xml = (OAI_FIXTURES / "hal-record.xml").read_text()

    monkeypatch.setattr(
        "bibliofabric_dashboard.routes.canon.validate_oai_url", lambda url: url
    )
    monkeypatch.setattr(
        "bibliofabric_dashboard.security.validate_oai_url", lambda url: url
    )
    httpx_mock.add_response(
        url=re.compile(r"https://repo\.example\.org/oai\?verb=Identify.*"),
        text=identify_xml,
        is_reusable=True,
    )
    httpx_mock.add_response(
        url=re.compile(r"https://repo\.example\.org/oai\?verb=ListRecords.*"),
        text=page_xml,
        is_reusable=True,
    )

    canon_svc = app_of(client).state.canon
    create_threads: list[int] = []
    start_run_threads: list[int] = []
    emit_threads: list[int] = []

    orig_create = canon_svc.jobs.create
    orig_start_run = canon_svc._start_run
    orig_emit = Job.emit

    def tracked_create(label: str) -> Job:
        create_threads.append(threading.get_ident())
        return orig_create(label)

    def tracked_start_run(*args: Any, **kwargs: Any) -> int:
        start_run_threads.append(threading.get_ident())
        return orig_start_run(*args, **kwargs)

    def tracked_emit(self: Job, name: str, data: dict[str, Any]) -> None:
        emit_threads.append(threading.get_ident())
        orig_emit(self, name, data)

    monkeypatch.setattr(canon_svc.jobs, "create", tracked_create)
    monkeypatch.setattr(canon_svc, "_start_run", tracked_start_run)
    monkeypatch.setattr(Job, "emit", tracked_emit)

    response = client.post(
        "/api/canon/harvest",
        json={"endpoint": endpoint, "enrich": False},
    )
    assert response.status_code == 200
    started = response.json()
    run_id = started["canon_run_id"]
    await_status(client, run_id, "done")

    assert len(create_threads) == 1
    loop_thread = create_threads[0]
    assert start_run_threads and all(tid != loop_thread for tid in start_run_threads)
    assert emit_threads and all(tid == loop_thread for tid in emit_threads)
