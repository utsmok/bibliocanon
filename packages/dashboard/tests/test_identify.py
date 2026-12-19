"""Identifier detection and run suggestions."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_doi_suggests_canon_and_runs(client: TestClient) -> None:
    response = client.post("/api/identify", json={"text": "10.1038/nature12373"})
    assert response.status_code == 200
    body = response.json()
    assert body["scheme"] == "doi"
    assert body["value"] == "10.1038/nature12373"
    canon = next(s for s in body["suggestions"] if s["action"] == "canon")
    assert canon["kind"] == "work"
    assert canon["pid"] == "doi:10.1038/nature12373"
    runs = [s for s in body["suggestions"] if s["action"] == "run"]
    clients = {run["run"]["client"] for run in runs}
    assert clients == {"crossref", "openalex", "datacite"}
    [crossref] = [r for r in runs if r["run"]["client"] == "crossref"]
    assert crossref["label"] == "Crossref works: get"
    assert crossref["run"]["args"] == {"id": "10.1038/nature12373"}


def test_doi_url_form(client: TestClient) -> None:
    response = client.post(
        "/api/identify", json={"text": "https://doi.org/10.1038/nature12373"}
    )
    assert response.json()["scheme"] == "doi"
    assert response.json()["value"] == "10.1038/nature12373"


def test_orcid_suggestions(client: TestClient) -> None:
    response = client.post("/api/identify", json={"text": "0000-0002-1825-0097"})
    assert response.json()["scheme"] == "orcid"
    runs = [s for s in response.json()["suggestions"] if s["action"] == "run"]
    clients = {run["run"]["client"] for run in runs}
    assert clients == {"orcid", "openalex"}


def test_funder_doi_is_an_organization(client: TestClient) -> None:
    response = client.post("/api/identify", json={"text": "10.13039/501100003246"})
    body = response.json()
    assert body["scheme"] == "funder"
    canon = next(s for s in body["suggestions"] if s["action"] == "canon")
    assert canon["kind"] == "organization"
    runs = {(s["run"]["client"], s["run"]["resource"]) for s in body["suggestions"][1:]}
    assert runs == {("crossref", "funders"), ("openalex", "funders")}


def test_openalex_id_names_its_kind(client: TestClient) -> None:
    response = client.post(
        "/api/identify", json={"text": "https://openalex.org/A5023888391"}
    )
    body = response.json()
    assert body["scheme"] == "openalex:A"
    assert body["suggestions"][0]["kind"] == "person"
    assert body["suggestions"][1]["run"]["resource"] == "authors"


def test_no_identifier(client: TestClient) -> None:
    response = client.post("/api/identify", json={"text": "just some words"})
    assert response.status_code == 200
    assert response.json()["scheme"] is None
    assert response.json()["suggestions"] == []


def test_raid_detected_before_doi_as_project(client: TestClient) -> None:
    for text in (
        "https://raid.org/10.26259/abcd1234",
        "https://raid.org.au/10.26259/abcd1234",
        "raid:https://raid.org/10.26259/abcd1234",
    ):
        response = client.post("/api/identify", json={"text": text})
        assert response.status_code == 200
        body = response.json()
        assert body["scheme"] == "raid", text
        canon = next(s for s in body["suggestions"] if s["action"] == "canon")
        assert canon["kind"] == "project"
        assert canon["pid"] == "raid:10.26259/abcd1234"


def test_award_patterns_detected_as_project(client: TestClient) -> None:
    ec = client.post("/api/identify", json={"text": "award:EC/101057699"}).json()
    assert ec["scheme"] == "award"
    assert ec["suggestions"][0]["kind"] == "project"
    assert ec["suggestions"][0]["pid"] == "award:EC/101057699"

    nih = client.post("/api/identify", json={"text": "NIH/5R01CA258298-05"}).json()
    assert nih["scheme"] == "award"
    assert nih["suggestions"][0]["kind"] == "project"
    assert nih["suggestions"][0]["pid"] == "award:NIH/R01CA258298"
