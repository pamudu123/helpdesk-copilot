"""Vercel entry point for the `agent` service (root `agent/` in the repo-root vercel.json).

The agent code is the package `agent` (relative imports, run locally as `python -m agent.main`
from the repo root). On Vercel the service root is this directory itself, so there is no parent
directory to import the package from: register this directory as the package `agent` first,
then build the ASGI app from the environment.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_DIR = Path(__file__).resolve().parent

if "agent" not in sys.modules:
    _spec = importlib.util.spec_from_file_location(
        "agent", _DIR / "__init__.py", submodule_search_locations=[str(_DIR)]
    )
    assert _spec is not None and _spec.loader is not None
    _pkg = importlib.util.module_from_spec(_spec)
    sys.modules["agent"] = _pkg
    _spec.loader.exec_module(_pkg)

from agent.main import create_app  # noqa: E402

app = create_app()
