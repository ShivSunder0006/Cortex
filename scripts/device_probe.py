"""Record what a phone has to work with: RAM, chip, CPU features, ABI, page size.

uv run python scripts/device_probe.py            # the one connected phone
uv run python scripts/device_probe.py --serial X
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from cortex_ml.device import Device

# The instruction-set features that decide which llama.cpp CPU library a phone can use.
CPU_FEATURES = {
    "asimddp": "dotprod",
    "asimdhp": "fp16",
    "i8mm": "i8mm",
    "sve": "sve",
    "sve2": "sve2",
    "sme": "sme",
}


def parse_cpu_features(cpuinfo: str) -> list[str]:
    """Features that every core has. Big and little cores can differ, and code runs on both."""
    per_core = [set(m.split()) for m in re.findall(r"^Features\s*:\s*(.+)$", cpuinfo, re.MULTILINE)]
    common = set.intersection(*per_core) if per_core else set()
    return [label for flag, label in CPU_FEATURES.items() if flag in common]


def parse_meminfo(meminfo: str) -> dict[str, int]:
    values = dict(re.findall(r"^(\w+):\s+(\d+) kB", meminfo, re.MULTILINE))
    names = {"MemTotal": "total", "MemAvailable": "available", "SwapTotal": "swap"}
    return {f"{label}_mb": int(values.get(key, 0)) // 1024 for key, label in names.items()}


def probe(device: Device) -> dict:
    ram = parse_meminfo(device.shell("cat /proc/meminfo"))
    freqs = device.shell("cat /sys/devices/system/cpu/cpu*/cpufreq/cpuinfo_max_freq 2>/dev/null", check=False)
    storage = device.shell("df -k /data | tail -1").split()
    abis = [a for a in device.prop("ro.product.cpu.abilist").split(",") if a]
    return {
        "probed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "device": f"{device.prop('ro.product.manufacturer')} {device.prop('ro.product.model')}",
        "chip": f"{device.prop('ro.soc.manufacturer')} {device.prop('ro.soc.model')}".strip()
        or device.prop("ro.board.platform"),
        "android": device.prop("ro.build.version.release"),
        "api": int(device.prop("ro.build.version.sdk")),
        "low_ram_device": device.prop("ro.config.low_ram") == "true",
        "abis": abis,
        "supports_64_bit": "arm64-v8a" in abis or "x86_64" in abis,
        "ram": ram,
        "free_storage_mb": int(storage[3]) // 1024,
        "page_size": int(device.shell("getconf PAGE_SIZE")),
        "core_max_mhz": [int(f) // 1000 for f in freqs.split() if f.isdigit()],
        "cpu_features": parse_cpu_features(device.shell("cat /proc/cpuinfo")),
        "emulator": device.prop("ro.kernel.qemu") == "1" or device.prop("ro.boot.qemu") == "1",
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--serial")
    parser.add_argument("--out", type=Path, default=Path("reports/devices"))
    args = parser.parse_args()

    facts = probe(Device.pick(args.serial))
    args.out.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", facts["device"].lower()).strip("-")
    path = args.out / f"{slug}.json"
    path.write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(facts, indent=2))
    print(f"\nSaved to {path}")
    if not facts["supports_64_bit"]:
        print(
            "WARNING: this phone runs 32-bit Android. Models need 64-bit, so only keyword search will work."
        )


if __name__ == "__main__":
    main()
