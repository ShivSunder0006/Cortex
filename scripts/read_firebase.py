"""Experiment J on a real phone in Firebase Test Lab: read the 40 test pages three times.

    uv run python -m scripts.read_firebase --project MY_PROJECT --phone guamna --android 30

Needs `gcloud` signed in, the program built from android/parser/src/main/cpp/read_pages.cpp, and both APKs:
    ./gradlew :app:assembleDebug :bench:assembleDebug -Pcortex.abis=arm64-v8a

Uploads the APKs, the program, the public reading models and the pages to the private bucket of the
project. Each start uses one of the day's 5 free runs on physical phones. `--dry-run` only packs the
archive and prints the command. Score the result with cortex_ml.evaluate.page_reader.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tarfile
from datetime import UTC, datetime
from pathlib import Path

from cortex_ml.device import REMOTE_DIR
from scripts.bench_firebase import APP, RESULTS_DIR, TEST


def pack(archive: Path, program: Path, models: Path, pages: list[Path]) -> None:
    with tarfile.open(archive, "w:gz", compresslevel=3) as tar:
        tar.add(program, "read_pages")
        for f in sorted(models.iterdir()):
            tar.add(f, f"m/{f.name}")
        for f in pages:
            tar.add(f, f"pages/{f.name}")


def describe(folder: Path) -> str:
    """The phone, its memory, and its battery temperature before each pass and at the end."""
    props = dict(
        re.findall(r"^\[(.+?)\]: \[(.*)\]$", (folder / "getprop.txt").read_text("utf-8"), re.MULTILINE)
    )
    ram = int(re.search(r"MemTotal:\s+(\d+)", (folder / "meminfo.txt").read_text("utf-8"))[1]) // 1024
    heat = [
        int(re.search(r"^\s*temperature: (\d+)", f.read_text("utf-8"), re.MULTILINE)[1]) / 10
        for f in sorted(folder.glob("battery*.txt"))
    ]
    chip = props.get("ro.soc.model") or props.get("ro.board.platform")
    return (
        f"{props['ro.product.manufacturer']} {props['ro.product.model']}, {chip}, {ram} MB, battery {heat} °C"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    # No default: gcloud's active project may belong to something else.
    parser.add_argument("--project", required=True)
    parser.add_argument("--phone", required=True)
    parser.add_argument("--android", required=True)
    parser.add_argument("--program", type=Path, default=Path("runs/layout/read_pages"))
    parser.add_argument("--models", type=Path, default=Path("models/readers/ncnn"))
    parser.add_argument("--pages", type=Path, default=Path("runs/scan/ppm"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    work = Path("runs/firebase") / f"{stamp}-read-{args.phone}"
    work.mkdir(parents=True)
    archive, pages = work / "reader.tar.gz", sorted(args.pages.glob("*.ppm"))
    pack(archive, args.program, args.models, pages)
    gcloud = shutil.which("gcloud") or "gcloud"
    command = [
        *(gcloud, "firebase", "test", "android", "run", "--quiet", f"--project={args.project}"),
        *("--type=instrumentation", f"--app={APP.as_posix()}", f"--test={TEST.as_posix()}"),
        "--test-targets=class dev.cortex.bench.PageReading",
        f"--device=model={args.phone},version={args.android},locale=en,orientation=portrait",
        "--timeout=45m",
        f"--other-files={REMOTE_DIR}/reader.tar.gz={archive.as_posix()}",
        f"--directories-to-pull={RESULTS_DIR}",
        *("--no-record-video", "--no-performance-metrics", "--no-auto-google-login"),
        *("--num-flaky-test-attempts=0", f"--results-dir={work.name}"),
    ]
    print(
        f"{len(pages)} pages, uploading {archive.stat().st_size / 1e6:.0f} MB\n{' '.join(command)}",
        flush=True,
    )
    if args.dry_run:
        return
    run = subprocess.run(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8"
    )
    (work / "gcloud.log").write_text(run.stdout, encoding="utf-8")
    print(run.stdout[-1500:])
    bucket = re.search(r"storage/browser/([^\]\s]+)", run.stdout)
    if not bucket:
        raise SystemExit(f"Test Lab did not start the run (exit {run.returncode})")
    source = f"gs://{bucket[1].rstrip('/')}/{args.phone}-*"
    subprocess.run(
        [gcloud, "storage", "cp", "-r", source, str(work), f"--project={args.project}"], check=True
    )
    found = next(work.rglob("getprop.txt"), None)
    if not found:
        raise SystemExit(f"No results came back. Logs are in {work}")
    print(f"{describe(found.parent)}\nSaved to {found.parent}")


if __name__ == "__main__":
    main()
