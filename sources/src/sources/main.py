"""Entry point: `uv run --project sources python -m sources.main` (port 8100)."""
from __future__ import annotations

import uvicorn

from .app import create_app
from .config import Settings
from .runtime import configure_logging


def main() -> None:
    configure_logging()
    settings = Settings.from_env()
    app = create_app(settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
