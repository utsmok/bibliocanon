"""Local web dashboard for the bibliofabric clients.

Start it with ``uv run bibliofabric dashboard``. The HTTP API lives in
:mod:`bibliofabric_dashboard.app` and the ``routes`` package; the OpenAPI
document the frontend types are generated from prints via
``uv run bibliofabric openapi``.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
