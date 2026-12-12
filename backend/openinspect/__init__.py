"""OpenInspect Vision — edge control-plane service (FastAPI).

Phase 1 exposes the system surface only:
  * identity / health / capability probing
  * device inventory
  * runtime state shared with the UI status bar

Everything is loopback-only and requires no network access. Responses are
wrapped in the ApiEnvelope contract the frontend client expects:
    { "data": <payload>, "transport": "local-api", "generatedAt": "<iso>" }

Domains owned by later phases (vision pipeline, inspection, events, reports)
are intentionally NOT implemented yet: the UI falls back to labelled demo
fixtures for them, and the fallback is visible in the status bar.
"""

from .app import create_app

__version__ = "0.1.0"
__all__ = ["create_app", "__version__"]
