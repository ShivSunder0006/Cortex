"""Measure generator models on a connected phone and save raw results plus a summary table.

    uv run python scripts/bench_device.py configs/bench_phase0.yaml
    uv run python scripts/bench_device.py configs/bench_phase0.yaml --only granite-350m --cases ctx512

A model that runs out of memory is recorded as a failed run. That is a result, not an error.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
from datetime import UTC, datetime
from pathlib import Path

import yaml

from cortex_ml.device import Device

CASE_FIELDS = ("mode", "ctx", "prompt", "gen", "repack", "mmap", "kvq8", "tokens", "pooling")


def median(result: dict, field: str) -> float:
    return statistics.median(run[field] for run in result["runs"])


def summary_table(results: list[dict]) -> str:
    lines = [
        "| Model | Case | Threads | File MB | Load s | Prompt tok/s | Answer tok/s | Peak RSS MB "
        "| Unreclaimable MB | Heat |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        head = f"| {r['name']} | {r['case']} | {r['threads']} |"
        if "failure" in r:
            lines.append(f"{head} | | | | | | {r['failure']} |")
            continue
        end = r["memory_end"]
        lines.append(
            f"{head} {r['model_bytes'] / 1e6:.0f} | {r['load_ms'] / 1000:.2f} "
            f"| {median(r, 'prompt_tokens_per_s'):.1f} | {median(r, 'generate_tokens_per_s'):.1f} "
            f"| {end['peak_rss_mb']} | {end['rss_anon_mb']} | {r['thermal_before']}→{r['thermal_after']} |"
        )
    return "\n".join(lines)


def encoder_table(results: list[dict]) -> str:
    """For search and answer models: the time to read one text."""
    lines = [
        "| Model | Tokens | Threads | File MB | Load ms | First ms | Then ms | Slowest ms | Peak RSS MB "
        "| Unreclaimable MB | Heat |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        head = f"| {r['name']} | {r['tokens']} | {r['threads']} |"
        if "failure" in r:
            lines.append(f"{head} | | | | | | | {r['failure']} |")
            continue
        end = r["memory_end"]
        lines.append(
            f"{head} {r['model_bytes'] / 1e6:.1f} | {r['load_ms']:.0f} | {r['first_ms']:.0f} "
            f"| {median(r, 'encode_ms'):.0f} | {max(x['encode_ms'] for x in r['runs']):.0f} "
            f"| {end['peak_rss_mb']} | {end['rss_anon_mb']} | {r['thermal_before']}→{r['thermal_after']} |"
        )
    return "\n".join(lines)


def tables(results: list[dict]) -> str:
    kinds = {True: encoder_table, False: summary_table}
    parts = {k: [r for r in results if (r.get("mode") == "encode") == k] for k in (False, True)}
    return "\n\n".join(kinds[k](rows) for k, rows in parts.items() if rows)


def device_slug(manufacturer: str, model: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{manufacturer} {model}".lower()).strip("-")


def write_summary(folder: Path, runs: int) -> None:
    """Rebuild the table from every saved result, so partial runs add to it instead of replacing it."""
    saved = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*__*.json"))]
    (folder / "summary.md").write_text(
        f"# Benchmark: {folder.name}\n\nMedian of {runs} runs per case. Raw data is in this folder.\n"
        "Peak RSS includes model pages mapped from disk. Unreclaimable is private memory that Android\n"
        f"cannot take back.\n\n{tables(saved)}\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("config", type=Path)
    parser.add_argument("--serial")
    parser.add_argument("--only", nargs="*", help="model names")
    parser.add_argument("--cases", nargs="*", help="case names")
    parser.add_argument("--threads", nargs="*", type=int)
    parser.add_argument("--cool", action="store_true", help="wait before each case until the phone is cool")
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--out", type=Path, default=Path("reports/bench"))
    args = parser.parse_args()

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    device = Device.pick(args.serial)
    slug = device_slug(device.prop("ro.product.manufacturer"), device.prop("ro.product.model"))
    folder = args.out / slug
    folder.mkdir(parents=True, exist_ok=True)

    results = []
    for name, model in config["models"].items():
        if args.only and name not in args.only:
            continue
        remote = device.push(args.models / model["file"])
        for case in config["cases"]:
            if name not in case.get("models", [name]):
                continue
            if args.cases and case["name"] not in args.cases:
                continue
            for threads in args.threads or config["threads"]:
                if args.cool and (heat := device.cool_down()) > 0:
                    print(f"Still at heat level {heat} after 15 minutes, measuring anyway", flush=True)
                extras = {k: case[k] for k in CASE_FIELDS if k in case}
                try:
                    result = device.run_harness(
                        **({"mode": "generate"} | extras), model=remote, threads=threads, runs=config["runs"]
                    )
                except (RuntimeError, TimeoutError) as e:
                    result = {"failure": str(e), **extras}
                result |= {
                    "name": name,
                    "case": case["name"],
                    "threads": threads,
                    "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
                }
                path = folder / f"{name}__{case['name']}__t{threads}.json"
                path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
                results.append(result)
                print(tables([result]).splitlines()[-1], flush=True)

    write_summary(folder, config["runs"])
    print(f"\nSaved {len(results)} results to {folder}")


if __name__ == "__main__":
    main()
