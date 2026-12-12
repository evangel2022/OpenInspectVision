"""Entry point: ``python -m openinspect`` (or ``python -m openinspect.app``)."""

from __future__ import annotations

import argparse

import uvicorn

from .config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenInspect Vision edge service")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    parser.add_argument("--reload", action="store_true", help="dev auto-reload (development only)")
    args = parser.parse_args()
    uvicorn.run(
        "openinspect.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
