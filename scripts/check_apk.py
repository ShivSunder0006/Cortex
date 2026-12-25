"""Fail if an APK is over its size limit, breaks on 16 KB pages, or cannot run any model.

uv run python scripts/check_apk.py android/app/build/outputs/apk/release/*.apk --max-mb 20
"""

from __future__ import annotations

import argparse
import struct
import sys
import zipfile
from pathlib import Path

PT_LOAD = 1
PAGE_16K = 16 * 1024


def load_alignment(elf: bytes) -> int:
    """The smallest alignment of any loadable segment in a 64-bit little-endian ELF file."""
    if elf[:6] != b"\x7fELF\x02\x01":
        raise ValueError("not a 64-bit little-endian ELF file")
    (offset,) = struct.unpack_from("<Q", elf, 32)
    size, count = struct.unpack_from("<HH", elf, 54)
    alignments = []
    for i in range(count):
        base = offset + i * size
        (kind,) = struct.unpack_from("<I", elf, base)
        if kind == PT_LOAD:
            alignments.append(struct.unpack_from("<Q", elf, base + 48)[0])
    if not alignments:
        raise ValueError("no loadable segment")
    return min(alignments)


def missing_cpu_libraries(names: list[str]) -> list[str]:
    """ggml loads its CPU code at runtime, so the build succeeds even when that code is left out."""
    abis = {n.split("/")[1] for n in names if n.endswith("/libggml.so")}
    return [
        f"lib/{abi} has libggml.so but no libggml-cpu-*.so, so no model can run"
        for abi in sorted(abis)
        if not any(n.startswith(f"lib/{abi}/libggml-cpu-") for n in names)
    ]


def slow_cpu_libraries(names: list[str]) -> list[str]:
    """ggml would choose these on newer phones, where they are slower. See docs/adr/0007."""
    return [
        f"{n} must be left out, it is slower than the armv8.6 library"
        for n in names
        if "cpu-android_armv9" in n
    ]


def check(path: Path, max_mb: float) -> list[str]:
    problems = []
    size_mb = path.stat().st_size / 1e6
    print(f"{path.name}: {size_mb:.2f} MB (limit {max_mb:g} MB)")
    if size_mb > max_mb:
        problems.append(f"{path.name} is {size_mb:.2f} MB, over the {max_mb:g} MB limit")
    groups: dict[str, int] = {}
    with zipfile.ZipFile(path) as apk:
        for info in apk.infolist():
            kind = (
                "native libraries"
                if info.filename.startswith("lib/")
                else ("code" if info.filename.endswith(".dex") else "resources and other")
            )
            groups[kind] = groups.get(kind, 0) + info.compress_size
            if not info.filename.endswith(".so"):
                continue
            alignment = load_alignment(apk.read(info))
            ok = alignment >= PAGE_16K
            print(
                f"  {info.filename:55} {info.compress_size / 1e6:6.2f} MB packed "
                f"{info.file_size / 1e6:6.2f} MB installed  "
                f"align {alignment // 1024} KB {'ok' if ok else 'TOO SMALL'}"
            )
            if not ok:
                problems.append(
                    f"{info.filename} is aligned to {alignment} bytes, 16 KB pages need {PAGE_16K}"
                )
        problems += missing_cpu_libraries(apk.namelist()) + slow_cpu_libraries(apk.namelist())
    for kind, size in sorted(groups.items(), key=lambda g: -g[1]):
        print(f"  {kind:55} {size / 1e6:6.2f} MB packed")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("apk", type=Path, nargs="+")
    parser.add_argument("--max-mb", type=float, default=20)
    args = parser.parse_args()
    problems = [p for apk in args.apk for p in check(apk, args.max_mb)]
    if problems:
        sys.exit("\n".join(["FAILED", *problems]))
    print("PASSED")


if __name__ == "__main__":
    main()
