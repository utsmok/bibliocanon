"""Settings: view, client values with the environment bridge, OAI-PMH test."""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request

from .. import registry
from ..paths import storage_paths
from ..schemas import (
    ClientSettings,
    ClientSpec,
    DashboardSettings,
    OaiRepository,
    OaiTestResult,
    SettingsUpdate,
    SettingsView,
    SettingValue,
    ValueOrigin,
)
from ..security import UnsafeEndpointError, safe_async_transport, validate_oai_url
from ..settings import SettingsStore
from . import services

router = APIRouter(prefix="/api/settings", tags=["settings"])

_MAX_REDIRECTS = 5
"""Redirect hops the OAI test follows; each hop is validated first."""


@router.get("")
def get_settings(app: Request) -> SettingsView:
    """Storage paths, dashboard settings, and every client's values."""
    store = services(app).settings_store
    clients = [_client_settings(spec, store) for spec in registry.get_catalog().clients]
    return SettingsView(
        paths=storage_paths(services(app).data_dir),
        dashboard=store.dashboard_settings(),
        clients=clients,
    )


@router.put("/clients/{module}")
async def put_client_settings(
    module: str, update: SettingsUpdate, app: Request
) -> ClientSettings:
    """Save (or, with ``None``, remove) client values; they land in the environment too."""
    spec = next((c for c in registry.get_catalog().clients if c.module == module), None)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"unknown client {module!r}")
    fields = {field.name: field for field in spec.settings}
    unknown = sorted(set(update.values) - set(fields))
    if unknown:
        raise HTTPException(
            status_code=422, detail=f"unknown settings fields: {', '.join(unknown)}"
        )
    env_names = {field.name: field.env for field in spec.settings}
    store = services(app).settings_store
    store.set_client_values(module, env_names, update.values)
    # Settings changed: this client rebuilds on its next use. Other clients,
    # and runs already holding this one, keep working.
    await services(app).pool.aclose(module)
    return _client_settings(spec, store)


@router.put("/dashboard")
def put_dashboard_settings(
    settings: DashboardSettings, app: Request
) -> DashboardSettings:
    """Replace the dashboard settings: OAI-PMH repositories, canon, cache."""
    for repository in settings.oai_repositories:
        validate_oai_url(repository.endpoint)
    store = services(app).settings_store
    store.set_dashboard_settings(settings)
    return store.dashboard_settings()


@router.post("/oai/test")
async def test_oai_repository(repository: OaiRepository) -> OaiTestResult:
    """Run the OAI Identify verb against one repository endpoint."""
    await asyncio.to_thread(validate_oai_url, repository.endpoint)
    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=False,
            trust_env=False,
            transport=safe_async_transport(),
        ) as client:
            response = await _oai_get(client, repository.endpoint, {"verb": "Identify"})
        response.raise_for_status()
        root = ET.fromstring(response.content)
        error = root.find(".//{*}error")
        if error is not None:
            return _oai_result(
                ok=False,
                error=f"OAI error: {error.get('code')}: {(error.text or '').strip()}",
            )
        identify = root.find(".//{*}Identify")
        if identify is None:
            return _oai_result(
                ok=False, error="the response carries no Identify element"
            )
        return OaiTestResult(
            ok=True,
            repository_name=identify.findtext("{*}repositoryName"),
            earliest_datestamp=identify.findtext("{*}earliestDatestamp"),
            granularity=identify.findtext("{*}granularity"),
        )
    except UnsafeEndpointError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except (httpx.HTTPError, ET.ParseError) as error:
        return _oai_result(ok=False, error=f"{type(error).__name__}: {error}")


async def _oai_get(
    client: httpx.AsyncClient, url: str, params: dict[str, str]
) -> httpx.Response:
    """GET ``url`` and follow redirects one validated hop at a time.

    httpx's own redirect following would fetch each target before the
    dashboard could check it, so every hop is validated first; a hop to
    a link-local or metadata address raises 422.
    """
    response = await client.get(url, params=params)
    hops = 0
    while response.is_redirect:
        if hops >= _MAX_REDIRECTS:
            raise httpx.TooManyRedirects(
                f"more than {_MAX_REDIRECTS} redirects from {url}"
            )
        target = response.url.join(response.headers["location"])
        await asyncio.to_thread(validate_oai_url, str(target))
        response = await client.send(client.build_request("GET", target))
        hops += 1
    return response


def _oai_result(*, ok: bool, error: str) -> OaiTestResult:
    return OaiTestResult(ok=ok, error=error)


def _client_settings(spec: ClientSpec, store: SettingsStore) -> ClientSettings:
    """One client's values, with secrets masked and origins resolved."""
    saved = store.client_values(spec.module)
    values: list[SettingValue] = []
    for field in spec.settings:
        in_saved = field.name in saved
        env_value = store.environment_value(field.env)
        actual = saved[field.name] if in_saved else env_value
        is_set = actual is not None
        value: Any
        hint: str | None
        if field.secret:
            value = None
            hint = str(actual)[-4:] if is_set else None
        else:
            value = actual if is_set else field.default
            hint = None
        origin: ValueOrigin
        if in_saved:
            origin = "settings"
        elif env_value is not None:
            origin = "environment"
        else:
            origin = "default"
        values.append(
            SettingValue(
                name=field.name, value=value, is_set=is_set, hint=hint, origin=origin
            )
        )
    return ClientSettings(module=spec.module, values=values)
