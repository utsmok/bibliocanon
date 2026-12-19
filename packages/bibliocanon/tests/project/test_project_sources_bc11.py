"""Tests for project source fixes (BC-11): OpenAlex fundref/ror and OpenAIRE variants."""

from __future__ import annotations

from urllib.parse import parse_qs, unquote, urlparse

import httpx

from bibliocanon.model import Pid
from bibliocanon.sources.project import SPECS

TIMEOUT = 5.0


def _spec(name: str):
    return next(item for item in SPECS if item.name == name)


def _mount(client, handler) -> None:
    base_url = str(client._http_client.base_url)
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url=base_url
    )


async def test_openalex_supports_fundref_and_ror_funder_codes(openalex_client) -> None:
    seen_filters: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(urlparse(str(request.url)).query)
        filt = unquote(query.get("filter", [""])[0])
        seen_filters.append(filt)
        if "10.13039/999999999" in filt:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/G1",
                            "funder_award_id": "ABC123",
                            "funder": {
                                "id": "https://openalex.org/F1",
                                "display_name": "Unknown FundRef Funder",
                                "doi": "https://doi.org/10.13039/999999999",
                            },
                        }
                    ]
                },
            )
        if "05xg72x27" in filt:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/G2",
                            "funder_award_id": "XYZ789",
                            "funder": {
                                "id": "https://openalex.org/F2",
                                "display_name": "Unknown ROR Funder",
                                "ror": "https://ror.org/05xg72x27",
                            },
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"results": []})

    _mount(openalex_client, handler)
    fundref_pid = Pid(scheme="award", value="fundref:999999999/ABC123")
    ror_pid = Pid(scheme="award", value="ror:05xg72x27/XYZ789")

    fetched = await _spec("openalex").fetch(
        openalex_client, [fundref_pid, ror_pid], TIMEOUT
    )

    assert [a.id for a in fetched.found[fundref_pid]] == ["https://openalex.org/G1"]
    assert [a.id for a in fetched.found[ror_pid]] == ["https://openalex.org/G2"]
    assert any("funder.doi:10.13039/999999999" in f for f in seen_filters)
    assert any("funder.ror:05xg72x27" in f for f in seen_filters)


async def test_openaire_tries_next_variant_when_first_funder_mismatches(
    openaire_client,
) -> None:
    seen_codes: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(urlparse(str(request.url)).query)
        filt = unquote(query.get("filter", [""])[0])
        code = filt.removeprefix("code:")
        seen_codes.append(code)
        if code == "W1219":
            # First variant returns a project from a different funder (NSF).
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "nsf::wrong",
                            "code": "W1219",
                            "fundings": [{"shortName": "NSF"}],
                        }
                    ]
                },
            )
        if code == "W 1219":
            # Second (spaced) variant returns the matching NWO project.
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "nwo::right",
                            "code": "W 1219",
                            "fundings": [{"shortName": "NWO"}],
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"results": []})

    _mount(openaire_client, handler)
    pid = Pid(scheme="award", value="NWO/W1219")

    fetched = await _spec("openaire").fetch(openaire_client, [pid], TIMEOUT)

    assert seen_codes == ["W1219", "W 1219"]
    assert [p.id for p in fetched.found[pid]] == ["nwo::right"]
