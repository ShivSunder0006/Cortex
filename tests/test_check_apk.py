import struct
import zipfile

import pytest

from scripts.check_apk import check, load_alignment


def elf(*alignments: int, note: int = 4) -> bytes:
    header = bytearray(64)
    header[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<Q", header, 32, 64)
    struct.pack_into("<HH", header, 54, 56, len(alignments) + 1)
    body = bytearray()
    for kind, align in [(4, note), *((1, a) for a in alignments)]:
        segment = bytearray(56)
        struct.pack_into("<I", segment, 0, kind)
        struct.pack_into("<Q", segment, 48, align)
        body += segment
    return bytes(header + body)


def test_smallest_loadable_segment_decides():
    assert load_alignment(elf(16384, 4096)) == 4096
    assert load_alignment(elf(16384, 65536)) == 16384


def test_rejects_other_files():
    with pytest.raises(ValueError, match="64-bit"):
        load_alignment(b"not an elf file at all")


def test_apk_problems(tmp_path):
    apk = tmp_path / "app.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("lib/arm64-v8a/good.so", elf(16384))
        z.writestr("lib/arm64-v8a/bad.so", elf(4096))
    assert len(check(apk, max_mb=20)) == 1
    assert len(check(apk, max_mb=0.0001)) == 2


def test_an_apk_that_cannot_run_models_is_a_problem(tmp_path):
    apk = tmp_path / "app.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("lib/arm64-v8a/libggml.so", elf(16384))
    assert "no model can run" in check(apk, max_mb=20)[0]
    with zipfile.ZipFile(apk, "a") as z:
        z.writestr("lib/arm64-v8a/libggml-cpu-android_armv8.0_1.so", elf(16384))
    assert check(apk, max_mb=20) == []


def test_slow_cpu_libraries_must_stay_out(tmp_path):
    apk = tmp_path / "app.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("lib/arm64-v8a/libggml-cpu-android_armv8.6_1.so", elf(16384))
        z.writestr("lib/arm64-v8a/libggml-cpu-android_armv9.0_1.so", elf(16384))
    problems = check(apk, max_mb=20)
    assert len(problems) == 1
    assert "armv9.0_1" in problems[0]
