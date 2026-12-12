"""Serve the built SPA with history-API fallback (standalone, stdlib only).

Used by ``scripts/verify_offline.ps1`` to prove the console boots and reports an
honest outage when the edge service is not running. This is NOT the product
server — the product serves the SPA from the FastAPI app — it only emulates the
static hosting contract (deep links return index.html) without any backend.
"""

from __future__ import annotations

import argparse
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class SpaHandler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        path = self.translate_path(self.path)
        if not os.path.exists(path) and not self.path.startswith('/assets/'):
            self.path = '/index.html'
        super().do_GET()

    def log_message(self, fmt: str, *args) -> None:  # noqa: ANN002
        sys.stderr.write("[static] " + (fmt % args) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--port', type=int, default=8090)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    os.chdir(root)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), SpaHandler)
    print(f"[static] serving {root} on http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
