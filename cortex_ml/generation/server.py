"""Runs llama.cpp's server at the version the app uses.

By default in the container from docker/llama-tools.Dockerfile. Set LLAMA_SERVER to the path of a
llama-server program to use that instead, for example on Kaggle.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

IMAGE = "cortex-llama-tools"


@dataclass(frozen=True)
class Server:
    url: str

    def post(self, path: str, **body: object) -> dict:
        request = urllib.request.Request(
            f"{self.url}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=600) as response:
            return json.load(response)

    def ready(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.url}/health", timeout=5) as response:
                return response.status == 200
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def llama_server(gguf: Path, options: Sequence[str] = (), start_seconds: int = 120) -> Iterator[Server]:
    port = _free_port()
    server = Server(f"http://127.0.0.1:{port}")
    if not gguf.exists():
        raise FileNotFoundError(gguf)
    if program := os.environ.get("LLAMA_SERVER"):
        command = [program, "-m", str(gguf), "--host", "127.0.0.1", "--port", str(port), *options]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        alive = lambda: process.poll() is None  # noqa: E731
        stop = lambda: (process.terminate(), process.wait(30))  # noqa: E731
        log = lambda: "start the server by hand to see its messages"  # noqa: E731
    else:
        command = ["docker", "run", "-d", "--cap-drop", "ALL", "-p", f"127.0.0.1:{port}:8080"]
        command += ["-v", f"{gguf.parent.resolve()}:/models:ro", IMAGE, "llama-server"]
        command += ["-m", f"/models/{gguf.name}", "--host", "0.0.0.0", "--port", "8080", *options]
        started = subprocess.run(command, capture_output=True, text=True)
        if started.returncode:
            raise RuntimeError(f"The container did not start: {started.stderr.strip()}")
        name = started.stdout.strip()

        def docker(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace")

        alive = lambda: docker("inspect", "-f", "{{.State.Running}}", name).stdout.strip() == "true"  # noqa: E731
        stop = lambda: docker("rm", "-f", name)  # noqa: E731
        log = lambda: docker("logs", "--tail", "15", name).stderr  # noqa: E731
    try:
        deadline = time.monotonic() + start_seconds
        while not server.ready():
            if not alive() or time.monotonic() > deadline:
                raise RuntimeError(f"llama-server did not start with {gguf.name}:\n{log()}")
            time.sleep(0.5)
        yield server
    finally:
        stop()
