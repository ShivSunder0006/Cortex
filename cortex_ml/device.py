"""Talk to one Android phone or emulator through adb."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

PACKAGE = "dev.cortex.app"
HARNESS = f"{PACKAGE}/.HarnessActivity"
# Files here can be pushed by adb and read by the app, without any storage permission.
REMOTE_DIR = "/data/local/tmp/cortex"


def adb_path() -> str:
    found = shutil.which("adb")
    if found:
        return found
    raise SystemExit("adb was not found. Add <Android SDK>/platform-tools to PATH.")


def connected_devices() -> list[str]:
    out = subprocess.run([adb_path(), "devices"], capture_output=True, text=True, check=True).stdout
    return [line.split()[0] for line in out.splitlines()[1:] if line.strip().endswith("device")]


@dataclass(frozen=True)
class Device:
    serial: str

    @classmethod
    def pick(cls, serial: str | None = None) -> Device:
        devices = connected_devices()
        if serial:
            if serial not in devices:
                raise SystemExit(f"Device {serial} is not connected. Connected: {devices or 'none'}")
            return cls(serial)
        if len(devices) != 1:
            raise SystemExit(f"Expected one device, found {devices or 'none'}. Choose one with --serial.")
        return cls(devices[0])

    def adb(self, *args: str, timeout: float = 600, check: bool = True) -> str:
        # Git Bash would otherwise rewrite /data/... into a Windows path.
        env = os.environ | {"MSYS_NO_PATHCONV": "1"}
        run = subprocess.run(
            [adb_path(), "-s", self.serial, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
        if check and run.returncode != 0:
            raise RuntimeError(f"adb {' '.join(args[:3])} failed: {run.stderr.strip() or run.stdout.strip()}")
        return run.stdout

    def shell(self, command: str, **kwargs) -> str:
        return self.adb("shell", command, **kwargs)

    def prop(self, name: str) -> str:
        return self.shell(f"getprop {name}").strip()

    def push(self, local: Path) -> str:
        """Copy a file unless the phone already has one of the same size. Returns the remote path."""
        remote = f"{REMOTE_DIR}/{local.name}"
        self.shell(f"mkdir -p {REMOTE_DIR}")
        size = self.shell(f"stat -c %s '{remote}' 2>/dev/null", check=False).strip()
        if size != str(local.stat().st_size):
            self.adb("push", str(local), remote, timeout=1800)
        self.shell(f"chmod 644 '{remote}'")
        return remote

    def run_harness(self, timeout: float = 900, **extras: str | int | bool) -> dict:
        """Run one measurement in a fresh app process and return its JSON result."""
        name = f"{uuid.uuid4().hex}.json"
        remote = f"/sdcard/Android/data/{PACKAGE}/files/harness/{name}"
        flags = {str: "--es", bool: "--ez", int: "--ei"}
        args = " ".join(
            f"{flags[type(v)]} {k} '{str(v).lower() if isinstance(v, bool) else v}'"
            for k, v in extras.items()
        )
        self.shell(f"am force-stop {PACKAGE}")
        self.shell("input keyevent KEYCODE_WAKEUP")
        started = self.shell(f"am start -W -n {HARNESS} --es out {name} {args}")
        if "Error" in started:
            raise RuntimeError(f"The harness did not start. Is the debug app installed?\n{started}")

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            text = self.shell(f"cat {remote} 2>/dev/null", check=False)
            if text.strip():
                self.shell(f"rm {remote}", check=False)
                result = json.loads(text)
                if "error" in result:
                    raise RuntimeError(result["error"])
                return result
            if not self.shell(f"pidof {PACKAGE}", check=False).strip():
                # Android kills the process without a message when memory runs out.
                raise RuntimeError("The app process died, most likely because the phone ran out of memory")
            time.sleep(1)
        self.shell(f"am force-stop {PACKAGE}")
        raise TimeoutError(f"No result after {timeout:.0f} s")
