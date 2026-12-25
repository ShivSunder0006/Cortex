"""Download the models named in a config file and verify them.

The first download records the exact repository commit and SHA-256 in configs/models.lock.json.
Every later download must match that record, so benchmarks always use the same bytes.

    uv run python scripts/fetch_models.py configs/bench_phase0.yaml
    uv run python scripts/fetch_models.py configs/bench_phase0.yaml --only granite-350m
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

LOCK = Path("configs/models.lock.json")
HUB = "https://huggingface.co"


def resolve(repo: str, file: str) -> dict:
    """Ask the Hub for the current commit, size and hash of one file."""
    with urllib.request.urlopen(f"{HUB}/api/models/{repo}", timeout=30) as r:
        commit = json.load(r)["sha"]
    with urllib.request.urlopen(f"{HUB}/api/models/{repo}/tree/{commit}?recursive=1", timeout=30) as r:
        entry = next((f for f in json.load(r) if f["path"] == file), None)
    if entry is None:
        raise SystemExit(f"{repo} has no file named {file}")
    return {
        "repo": repo,
        "file": file,
        "commit": commit,
        "bytes": entry["size"],
        "sha256": entry["lfs"]["oid"],
    }


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def download(pin: dict, folder: Path) -> Path:
    target = folder / pin["file"]
    if target.exists() and target.stat().st_size == pin["bytes"] and sha256(target) == pin["sha256"]:
        return target
    partial = target.with_suffix(target.suffix + ".partial")
    have = partial.stat().st_size if partial.exists() else 0
    if have < pin["bytes"]:
        url = f"{HUB}/{pin['repo']}/resolve/{pin['commit']}/{pin['file']}"
        request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        with urllib.request.urlopen(request, timeout=60) as r:
            # A server that ignores the range sends the whole file again.
            mode = "ab" if have and r.status == 206 else "wb"
            with partial.open(mode) as f:
                while block := r.read(1 << 20):
                    f.write(block)
    actual = sha256(partial)
    if actual != pin["sha256"]:
        partial.unlink()
        raise SystemExit(f"{pin['file']}: hash mismatch, expected {pin['sha256']}, got {actual}")
    partial.replace(target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("config", type=Path)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--folder", type=Path, default=Path("models"))
    args = parser.parse_args()

    models = yaml.safe_load(args.config.read_text(encoding="utf-8"))["models"]
    lock = json.loads(LOCK.read_text(encoding="utf-8")) if LOCK.exists() else {}
    wanted = {name: m for name, m in models.items() if not args.only or name in args.only}
    for name, m in wanted.items():
        known = lock.get(name)
        if not known or (known["repo"], known["file"]) != (m["repo"], m["file"]):
            lock[name] = resolve(m["repo"], m["file"])
    LOCK.write_text(json.dumps(dict(sorted(lock.items())), indent=2) + "\n", encoding="utf-8")

    args.folder.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        for path in pool.map(lambda name: download(lock[name], args.folder), wanted):
            print(f"{path}  {path.stat().st_size / 1e6:.1f} MB  verified")


if __name__ == "__main__":
    main()
