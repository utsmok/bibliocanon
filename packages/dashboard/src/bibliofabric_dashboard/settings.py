"""Settings of the dashboard: ``settings.json``, the environment bridge, masking.

Saved client values are written into ``os.environ`` (``OPENALEX_API_KEY``
and friends) on load and on save, so every bibliofabric settings class and
every bibliocanon-built settings class sees them. The environment variables
the dashboard itself sets are tracked; a variable that already existed is
never overwritten silently and a removed saved value restores the previous
environment value or unsets it.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from .schemas import DashboardSettings

logger = logging.getLogger(__name__)

_MODE_PRIVATE = 0o600


def _stringify(value: Any) -> str:
    """Render one saved value the way pydantic-settings reads it back."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)


class SettingsStore:
    """Reads and writes ``settings.json`` and bridges values into the environment."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.settings_file = data_dir / "settings.json"
        self._env_backup: dict[str, str | None] = {}
        self._dashboard_env: set[str] = set()
        self._data: dict[str, Any] = {}
        self._lock = threading.Lock()

    # --- persistence ----------------------------------------------------

    def load(self) -> None:
        """Load ``settings.json`` when present and bridge saved values into the environment."""
        with self._lock:
            if self.settings_file.exists():
                try:
                    loaded = json.loads(self.settings_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as error:
                    logger.warning(
                        "Cannot read %s (%s); using defaults.",
                        self.settings_file,
                        error,
                    )
                    loaded = {}
                self._data = loaded if isinstance(loaded, dict) else {}
            clients = self._client_data()
            env_names = self._data.get("env_names")
            if isinstance(env_names, dict):
                for module, values in clients.items():
                    for field, value in values.items():
                        name = env_names.get(module, {}).get(field)
                        if isinstance(name, str) and value is not None:
                            self._set_env(name, value)

    def save(self) -> None:
        """Write ``settings.json`` atomically, private from the moment it exists."""
        text = json.dumps(self._data, indent=2, sort_keys=True) + "\n"
        tmp_file = self.settings_file.with_suffix(".json.tmp")
        descriptor = os.open(
            tmp_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, _MODE_PRIVATE
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            tmp_file.replace(self.settings_file)
        except BaseException:
            tmp_file.unlink(missing_ok=True)
            raise

    # --- client values ---------------------------------------------------

    def _client_data(self) -> dict[str, dict[str, Any]]:
        clients = self._data.get("clients")
        if not isinstance(clients, dict):
            clients = {}
            self._data["clients"] = clients
        return clients

    def client_values(self, module: str) -> dict[str, Any]:
        """Saved values of one client (secrets in clear; masking happens on read)."""
        with self._lock:
            return dict(self._client_data().get(module, {}))

    def set_client_values(
        self, module: str, env_names: dict[str, str], values: dict[str, Any]
    ) -> None:
        """Save (or with ``None`` remove) client values and update the environment.

        ``env_names`` maps field name to the settings environment variable of
        that field, as computed by the catalog.
        """
        with self._lock:
            saved = self._client_data().setdefault(module, {})
            names = self._data.setdefault("env_names", {})
            if not isinstance(names, dict):
                names = {}
                self._data["env_names"] = names
            module_names = names.setdefault(module, {})
            for field, value in values.items():
                env_name = env_names[field]
                module_names[field] = env_name
                if value is None:
                    saved.pop(field, None)
                    self._restore_env(env_name)
                else:
                    saved[field] = value
                    self._set_env(env_name, value)
            self.save()

    # --- dashboard settings ------------------------------------------------

    def dashboard_settings(self) -> DashboardSettings:
        """The dashboard section: OAI-PMH repositories, canon, cache."""
        with self._lock:
            return DashboardSettings.model_validate(self._data.get("dashboard") or {})

    def set_dashboard_settings(self, settings: DashboardSettings) -> None:
        """Replace the dashboard section and save."""
        with self._lock:
            self._data["dashboard"] = settings.model_dump(mode="json")
            self.save()

    # --- environment bridge ------------------------------------------------

    def _set_env(self, env_name: str, value: Any) -> None:
        if env_name not in self._env_backup:
            self._env_backup[env_name] = os.environ.get(env_name)
        os.environ[env_name] = _stringify(value)
        self._dashboard_env.add(env_name)

    def _restore_env(self, env_name: str) -> None:
        self._dashboard_env.discard(env_name)
        prior = self._env_backup.get(env_name)
        if prior is None:
            if env_name in self._env_backup:
                os.environ.pop(env_name, None)
        else:
            os.environ[env_name] = prior

    def environment_value(self, env_name: str) -> str | None:
        """Current value of one settings environment variable, if any."""
        return os.environ.get(env_name)
