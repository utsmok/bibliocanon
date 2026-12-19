"""Resolve where the dashboard keeps its files."""

from __future__ import annotations

import os
from pathlib import Path

from .schemas import StoragePaths

ENV_OVERRIDE = "BIBLIOFABRIC_DASHBOARD_DIR"


def resolve_data_dir(explicit: Path | None = None) -> Path:
    """Return the dashboard data directory.

    ``explicit`` wins, then ``$BIBLIOFABRIC_DASHBOARD_DIR``, then
    ``$XDG_DATA_HOME/bibliofabric``, then ``~/.local/share/bibliofabric``.
    The directory is not created here; the app lifespan creates it.
    """
    if explicit is not None:
        return Path(explicit)
    if env := os.environ.get(ENV_OVERRIDE):
        return Path(env)
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "bibliofabric"


def storage_paths(data_dir: Path) -> StoragePaths:
    """Return the file locations inside ``data_dir``."""
    return StoragePaths(
        data_dir=str(data_dir),
        settings_file=str(data_dir / "settings.json"),
        cache_db=str(data_dir / "cache.sqlite"),
        canon_db=str(data_dir / "canon.sqlite"),
        http_cache_db=str(data_dir / "http_cache.sqlite"),
    )
