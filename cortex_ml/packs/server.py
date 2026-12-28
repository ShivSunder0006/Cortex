"""Offer the packs of `cortex_ml.packs.catalog` on this computer, for debug builds of the app.

uv run python -m cortex_ml.packs.server
adb reverse tcp:8000 tcp:8000

It listens only on this computer. `adb reverse` lets the phone reach it. `--slow` and `--cut` imitate a bad
network.
"""

from __future__ import annotations

import argparse
import re
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BLOCK = 64 * 1024


def requested_start(header: str | None, size: int) -> int | None:
    """Where to begin, or None if the request makes no sense. The app only ever sends `bytes=N-`."""
    if header is None:
        return 0
    match = re.fullmatch(r"bytes=(\d+)-", header.strip())
    if match is None:
        return 0
    start = int(match[1])
    return start if start < size else None


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, folder: Path, slow: float, cut: int, **kwargs) -> None:
        self.folder, self.slow, self.cut = folder, slow, cut
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        name = self.path.lstrip("/")
        file = self.folder / name
        # A plain name only, so no request can leave the folder.
        if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or not file.is_file():
            self.send_error(404)
            return
        size = file.stat().st_size
        start = requested_start(self.headers.get("Range"), size)
        if start is None:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
        self.send_header("Content-Length", str(size - start))
        self.end_headers()
        sent = 0
        with file.open("rb") as source:
            source.seek(start)
            while block := source.read(BLOCK):
                if self.cut and sent >= self.cut:
                    self.close_connection = True
                    return
                self.wfile.write(block)
                sent += len(block)
                if self.slow:
                    time.sleep(len(block) / (self.slow * 1_000_000))


def serve(folder: Path, port: int, slow: float = 0, cut: int = 0) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, folder=folder, slow=slow, cut=cut))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--folder", type=Path, default=Path("runs/packs/server"))
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--slow", type=float, default=0, help="megabytes per second")
    parser.add_argument("--cut", type=int, default=0, help="end each connection after this many bytes")
    args = parser.parse_args()
    if not (args.folder / "catalog.txt").exists():
        raise SystemExit(f"No catalog.txt in {args.folder}. Run cortex_ml.packs.catalog first.")
    print(f"http://127.0.0.1:{args.port}/catalog.txt")
    serve(args.folder, args.port, args.slow, args.cut).serve_forever()


if __name__ == "__main__":
    main()
