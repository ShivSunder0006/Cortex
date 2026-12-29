"""Make and sign the list of model packs that the app can download.

uv run python -m cortex_ml.packs.catalog new-key D:/keys/cortex.pem
uv run python -m cortex_ml.packs.catalog build --key D:/keys/cortex.pem --sequence 1

`new-key` asks for a passphrase. Keep the file outside this repository, with a backup: whoever has it can send
models to every phone with the app, and without it nobody can update them.

`build` writes a folder that any web server can offer, and one file for each pack that works without a
network. The first line of `catalog.txt` is the signature of everything after it (JSON, byte for byte).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

# docs/adr/0003 and 0014
LIMITS = {"core": 40_000_000, "lite": 185_000_000, "standard": 340_000_000, "reader": 12_000_000}
ROOT = Path(__file__).resolve().parents[2]


def openssl(*args: str | Path, stdin: bytes | None = None) -> bytes:
    """Asks for the passphrase itself, so this script never sees it."""
    return subprocess.run(
        ["openssl", *map(str, args)], input=stdin, stdout=subprocess.PIPE, check=True
    ).stdout


def new_key(path: Path, passphrase: bool = True) -> str:
    path = path.resolve()
    if path.exists():
        raise SystemExit(f"{path} exists. A new key would lock out every phone that knows the old one.")
    if passphrase and path.is_relative_to(ROOT):
        raise SystemExit("Keep the key outside the repository, or one wrong commit publishes it.")
    path.parent.mkdir(parents=True, exist_ok=True)
    cipher = ["-aes256"] if passphrase else []
    curve = ["-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"]
    openssl("genpkey", *curve, *cipher, "-out", path)
    return public_key(path)


def public_key(key: Path) -> str:
    """What the app needs to check signatures. Not a secret."""
    return base64.b64encode(openssl("pkey", "-in", key, "-pubout", "-outform", "DER")).decode()


def sign(content: bytes, key: Path) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "content"
        file.write_bytes(content)
        signature = openssl("dgst", "-sha256", "-sign", key, file)
    return base64.b64encode(signature) + b"\n" + content


def verify(signed: bytes, key: Path) -> bytes:
    """The content, if the signature is right."""
    line, content = signed.split(b"\n", 1)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        (folder / "content").write_bytes(content)
        (folder / "signature").write_bytes(base64.b64decode(line, validate=True))
        (folder / "key").write_bytes(base64.b64decode(public_key(key)))
        check = ["-keyform", "DER", "-verify", folder / "key", "-signature", folder / "signature"]
        openssl("dgst", "-sha256", *check, folder / "content")
    return content


def describe(config: dict, sequence: int, root: Path = ROOT) -> tuple[dict, dict[str, Path]]:
    """The list for the app, and which file belongs to which name on the server."""
    if sequence < 1:
        raise SystemExit("The sequence starts at 1")
    packs, sources = [], {}
    for pack in config["packs"]:
        files = []
        for entry in pack["files"]:
            source = root / entry["source"]
            content = source.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            # Named by content: a new version can share files with the old one, and nothing is ever replaced.
            files.append({"role": entry["role"], "path": digest, "bytes": len(content), "sha256": digest})
            sources[digest] = source
        size = sum(f["bytes"] for f in files)
        if size > LIMITS[pack["tier"]]:
            raise SystemExit(f"{pack['id']} has {size:,} bytes, the limit is {LIMITS[pack['tier']]:,}")
        packs.append({**pack, "files": files})
    return {"format": config["format"], "sequence": sequence, "packs": packs}, sources


def build(config: dict, sequence: int, key: Path, out: Path, root: Path = ROOT) -> list[Path]:
    catalog, sources = describe(config, sequence, root)
    signed = sign(json.dumps(catalog, indent=1, ensure_ascii=False).encode(), key)
    out.mkdir(parents=True, exist_ok=True)
    for name, source in sources.items():
        shutil.copyfile(source, out / name)
    written = []
    for pack in catalog["packs"]:
        # The list comes first, so the app knows what to expect before it reads the large files.
        file = out / f"{pack['id']}-{pack['version']}.cortexpack"
        with zipfile.ZipFile(file, "w", zipfile.ZIP_STORED) as archive:
            archive.writestr("catalog.txt", signed)
            for entry in pack["files"]:
                archive.write(sources[entry["path"]], entry["path"])
        written.append(file)
    # Last, so that a server never offers a list before its files.
    (out / "catalog.txt").write_bytes(signed)
    return [*written, out / "catalog.txt"]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("new-key")
    make.add_argument("path", type=Path)
    make.add_argument("--for-tests", action="store_true", help="no passphrase, never for a released app")
    show = commands.add_parser("public-key")
    show.add_argument("path", type=Path)
    pack = commands.add_parser("build")
    pack.add_argument("--config", type=Path, default=ROOT / "configs/packs.json")
    pack.add_argument(
        "--sequence", type=int, required=True, help="higher than all before, or phones refuse it"
    )
    pack.add_argument("--key", type=Path, required=True)
    pack.add_argument("--out", type=Path, default=ROOT / "runs/packs/server")
    args = parser.parse_args()
    if args.command == "new-key":
        print("Public key for the app:", new_key(args.path, passphrase=not args.for_tests), sep="\n")
    elif args.command == "public-key":
        print(public_key(args.path))
    else:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        for file in build(config, args.sequence, args.key, args.out):
            print(f"{file.stat().st_size:>12,}  {file}")


if __name__ == "__main__":
    main()
