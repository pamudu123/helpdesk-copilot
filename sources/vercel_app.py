"""Vercel entry point for the `sources` service (root `sources/` in the repo-root vercel.json).

The package lives in `src/sources`. Put `src` on the import path in case the build installs only
the dependencies and not the project itself, then build the ASGI app from the environment.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from sources.app import create_app  # noqa: E402
from sources.config import Settings  # noqa: E402
from sources.runtime import configure_logging  # noqa: E402

configure_logging()
app = create_app(Settings.from_env())
