"""Run the phone benchmark on a real phone in Firebase Test Lab, then save results like bench_device.py.

    uv run python scripts/bench_firebase.py configs/bench_phase0.yaml --project MY_PROJECT \\
        --phone a06 --android 35 --only smollm2-135m granite-350m

Needs `gcloud` signed in, and both APKs:
    ./gradlew :app:assembleDebug :bench:assembleDebug -Pcortex.abis=arm64-v8a

Uploads the two APKs, the plan and the chosen model files to Google. Each start uses one of the day's free
physical-phone runs (5 on the no-cost plan). `--dry-run` only writes the plan and prints the command.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import yaml

from cortex_ml.device import REMOTE_DIR
from scripts.bench_device import CASE_FIELDS, device_slug, tables, write_summary
from scripts.device_probe import parse_cpu_features

APP = Path("android/app/build/outputs/apk/debug/app-debug.apk")
TEST = Path("android/bench/build/outputs/apk/debug/bench-debug.apk")
RESULTS_DIR = "/sdcard/Android/media/dev.cortex.bench/results"
MAX_MINUTES = 45  # Test Lab's limit on physical phones


def make_plan(
    config: dict, only: list[str] | None, cases: list[str] | None, threads: list[int], budget_s: int
):
    """Every chosen model runs its first case before any model runs its second, in case time runs out."""
    models = {k: v for k, v in config["models"].items() if not only or k in only}
    chosen = [c for c in config["cases"] if not cases or c["name"] in cases]
    if not models or not chosen:
        raise SystemExit("No model or case matches")
    return {
        "budget_s": budget_s,
        "case_timeout_s": 900,
        "cases": [
            {
                "id": f"{name}__{case['name']}__t{t}",
                "extras": {
                    "mode": "generate",
                    "model": f"{REMOTE_DIR}/{model['file']}",
                    "threads": t,
                    "runs": config["runs"],
                    **{k: case[k] for k in CASE_FIELDS if k in case},
                },
            }
            for case in chosen
            for t in threads
            for name, model in models.items()
            if name in case.get("models", models)
        ],
    }


def import_results(pulled: Path, out: Path, runs: int) -> Path:
    """Turn the files from the phone into the layout of reports/bench/<phone>/."""
    props = dict(
        re.findall(r"^\[(.+?)\]: \[(.*)\]$", (pulled / "getprop.txt").read_text("utf-8"), re.MULTILINE)
    )
    folder = out / device_slug(props["ro.product.manufacturer"], props["ro.product.model"])
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    for path in sorted(pulled.glob("*__*__t*.json")):
        name, case, threads = path.stem.split("__")
        result = json.loads(path.read_text("utf-8")) | {
            "name": name,
            "case": case,
            "threads": int(threads[1:]),
            "measured_at": now,
            "source": "Firebase Test Lab",
        }
        (folder / path.name).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(tables([result]).splitlines()[-1])
    ram_kb = int(re.search(r"MemTotal:\s+(\d+)", (pulled / "meminfo.txt").read_text("utf-8"))[1])
    phone = {
        "device": f"{props['ro.product.manufacturer']} {props['ro.product.model']}",
        "chip": f"{props.get('ro.soc.manufacturer', '')} {props.get('ro.soc.model', '')}".strip()
        or props.get("ro.board.platform"),
        "api": int(props["ro.build.version.sdk"]),
        "low_ram_device": props.get("ro.config.low_ram") == "true",
        "abis": props["ro.product.cpu.abilist"].split(","),
        "ram_total_mb": ram_kb // 1024,
        "cpu_features": parse_cpu_features((pulled / "cpuinfo.txt").read_text("utf-8")),
    }
    (folder / "phone.json").write_text(json.dumps(phone, indent=2) + "\n", encoding="utf-8")
    write_summary(folder, runs)
    skipped = (
        json.loads((pulled / "skipped.json").read_text("utf-8"))
        if (pulled / "skipped.json").exists()
        else None
    )
    if skipped is None:
        print("WARNING: the run stopped before the end of the plan")
    elif skipped:
        print(f"Not measured, out of time: {', '.join(skipped)}")
    return folder


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("config", type=Path)
    # No default: gcloud's active project may belong to something else.
    parser.add_argument("--project", required=True)
    parser.add_argument(
        "--phone", required=True, help="model ID from: gcloud firebase test android models list"
    )
    parser.add_argument("--android", required=True, help="API level, for example 35")
    parser.add_argument("--only", nargs="*", help="model names")
    parser.add_argument("--cases", nargs="*", help="case names")
    parser.add_argument("--threads", nargs="*", type=int)
    parser.add_argument("--minutes", type=int, default=MAX_MINUTES)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--out", type=Path, default=Path("reports/bench"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not 10 <= args.minutes <= MAX_MINUTES:
        raise SystemExit(f"--minutes must be between 10 and {MAX_MINUTES}")

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    # Stop 5 minutes early, so the test ends by itself and its files are collected.
    plan = make_plan(
        config, args.only, args.cases, args.threads or config["threads"], (args.minutes - 5) * 60
    )
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    work = Path("runs/firebase") / f"{stamp}-{args.phone}"
    work.mkdir(parents=True)
    plan_path = work / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    files = sorted({Path(c["extras"]["model"]).name for c in plan["cases"]})
    push = {f"{REMOTE_DIR}/plan.json": plan_path} | {f"{REMOTE_DIR}/{f}": args.models / f for f in files}
    for path in [APP, TEST, *push.values()]:
        if not path.exists():
            raise SystemExit(f"{path} is missing")
    gcloud = shutil.which("gcloud") or "gcloud"
    command = [
        *(gcloud, "firebase", "test", "android", "run", "--quiet", f"--project={args.project}"),
        *("--type=instrumentation", f"--app={APP.as_posix()}", f"--test={TEST.as_posix()}"),
        f"--device=model={args.phone},version={args.android},locale=en,orientation=portrait",
        f"--timeout={args.minutes}m",
        "--other-files=" + ",".join(f"{k}={v.as_posix()}" for k, v in push.items()),
        f"--directories-to-pull={RESULTS_DIR}",
        # Recording and profiling would take CPU time away from the benchmark.
        *("--no-record-video", "--no-performance-metrics", "--no-auto-google-login"),
        *("--num-flaky-test-attempts=0", f"--results-dir={stamp}-{args.phone}"),
    ]
    upload_mb = sum(p.stat().st_size for p in push.values()) / 1e6
    print(f"{len(plan['cases'])} measurements, uploading {upload_mb:.0f} MB")
    print(" ".join(command), flush=True)
    if args.dry_run:
        return

    run = subprocess.run(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8"
    )
    (work / "gcloud.log").write_text(run.stdout, encoding="utf-8")
    print(run.stdout[-3000:])
    # A failed test can still have useful results, so look for them whatever the exit code is.
    bucket = re.search(r"storage/browser/([^\]\s]+)", run.stdout)
    if not bucket:
        raise SystemExit(f"Test Lab did not start the run (exit {run.returncode})")
    # Only the phone's folder: the one above it also holds the uploaded models.
    subprocess.run(
        [
            gcloud,
            "storage",
            "cp",
            "-r",
            f"gs://{bucket[1].rstrip('/')}/{args.phone}-*",
            str(work),
            f"--project={args.project}",
        ],
        check=True,
    )
    found = next(work.rglob("getprop.txt"), None)
    if not found:
        raise SystemExit(f"No results came back. Logs are in {work}")
    print(f"\nSaved to {import_results(found.parent, args.out, config['runs'])}")


if __name__ == "__main__":
    main()
