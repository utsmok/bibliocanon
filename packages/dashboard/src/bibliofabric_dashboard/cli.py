"""The ``bibliofabric`` command: ``dashboard`` and ``openapi``."""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from .app import STATIC_DIR, create_app
from .paths import ENV_OVERRIDE, resolve_data_dir

logger = logging.getLogger(__name__)

_DEFAULT_PORT = 8765


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``bibliofabric`` command."""
    parser = argparse.ArgumentParser(
        prog="bibliofabric",
        description="The bibliofabric command line: the local dashboard and OpenAPI export.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    dashboard = subparsers.add_parser(
        "dashboard", help="run the local dashboard web app"
    )
    dashboard.add_argument(
        "--host", default="127.0.0.1", help="bind address (default 127.0.0.1)"
    )
    dashboard.add_argument(
        "--port", type=int, default=_DEFAULT_PORT, help="port (default 8765)"
    )
    dashboard.add_argument(
        "--data-dir", type=Path, default=None, help="data directory override"
    )
    dashboard.add_argument(
        "--no-browser", action="store_true", help="do not open a browser window"
    )
    dashboard.add_argument(
        "--skip-build",
        action="store_true",
        help="do not run the frontend build, even when it looks stale",
    )
    dashboard.add_argument(
        "--reload", action="store_true", help="restart the server on Python changes"
    )
    subparsers.add_parser("openapi", help="print the OpenAPI JSON of the dashboard API")
    args = parser.parse_args(argv)
    if args.command == "openapi":
        print(json.dumps(create_app().openapi()))
        return 0
    return _dashboard(args)


def _dashboard(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args.data_dir)
    if not args.skip_build:
        _build_frontend()
    built = (STATIC_DIR / "index.html").is_file()
    if not built:
        print(
            "The dashboard frontend is not built; the API serves on "
            f"http://{args.host}:{args.port} and /docs. Build it with:\n"
            "  cd packages/dashboard/frontend && npm ci && npm run build",
            file=sys.stderr,
        )
    if not args.no_browser:
        threading.Timer(
            1.5,
            webbrowser.open,
            args=(f"http://{args.host}:{args.port}",),
        ).start()
    import uvicorn  # noqa: PLC0415 - only the dashboard command needs it

    if args.reload:
        os.environ[ENV_OVERRIDE] = str(data_dir)
        uvicorn.run(
            "bibliofabric_dashboard.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=True,
            log_level="info",
        )
    else:
        uvicorn.run(
            create_app(data_dir),
            host=args.host,
            port=args.port,
            log_level="info",
        )
    return 0


def _build_frontend() -> bool:
    """Build the SPA when it is missing or older than the frontend sources."""
    # static/ sits in src/bibliofabric_dashboard/; the frontend in packages/dashboard/.
    dashboard_dir = STATIC_DIR.parents[2]
    frontend = dashboard_dir / "frontend"
    if not frontend.is_dir():
        return False
    static = STATIC_DIR
    if static.is_dir() and (static / "index.html").is_file():
        newest_source = max(
            (
                path.stat().st_mtime
                for path in (frontend / "src").rglob("*")
                if path.is_file()
            ),
            default=0.0,
        )
        if newest_source <= (static / "index.html").stat().st_mtime:
            return True
    npm = shutil.which("npm")
    if npm is None:
        print(
            "npm is not on PATH, so the frontend cannot be built. Install "
            "Node.js, or start with --skip-build to run the API only.",
            file=sys.stderr,
        )
        return False
    commands = []
    if not (frontend / "node_modules").is_dir():
        commands.append(["npm", "ci"])
    commands.append(["npm", "run", "build"])
    for command in commands:
        result = subprocess.run(command, cwd=frontend, check=False)  # noqa: S603
        if result.returncode != 0:
            print(
                "The frontend build failed (exit "
                f"{result.returncode}). The API still serves; start with "
                "--skip-build to silence this, or fix the build.",
                file=sys.stderr,
            )
            return False
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
