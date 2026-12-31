"""Print one Linux health snapshot on the monitored host. No network access."""

import json
import os
import subprocess
import time
from pathlib import Path


def memory_usage() -> tuple[float | None, float | None]:
    try:
        fields = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            name, _, value = line.partition(":")
            if name in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
                fields[name] = int(value.split()[0])
    except OSError, ValueError, IndexError:
        return None, None

    def used(total: str, free: str) -> float | None:
        capacity = fields.get(total, 0)
        if total == "SwapTotal" and fields.get(total) == 0:
            return 0.0
        remaining = fields.get(free, -1)
        if capacity <= 0 or not 0 <= remaining <= capacity:
            return None
        return round((capacity - remaining) * 100 / capacity, 1)

    return used("MemTotal", "MemAvailable"), used("SwapTotal", "SwapFree")


def percent(total: int, free: int, available: int) -> int | None:
    used = total - free
    size = used + available
    if used < 0 or available < 0 or size <= 0:
        return None
    return (100 * used + size - 1) // size


def clock_sync() -> str | None:
    try:
        value = subprocess.run(
            ["/usr/bin/timedatectl", "show", "--property=NTPSynchronized", "--value"],
            capture_output=True,
            check=True,
            text=True,
            timeout=2,
        ).stdout.strip()
    except OSError, subprocess.SubprocessError:
        return None
    return value if value in {"yes", "no"} else None


def filesystem_usage() -> tuple[int | None, int | None]:
    """Ignore immutable root images and measure the writable data filesystem."""
    try:
        fs = os.statvfs("/")
        if fs.f_flag & os.ST_RDONLY:
            fs = os.statvfs("/var")
            if fs.f_flag & os.ST_RDONLY:
                return None, None
    except OSError:
        return None, None
    return (
        percent(fs.f_blocks, fs.f_bfree, fs.f_bavail),
        percent(fs.f_files, fs.f_ffree, fs.f_favail),
    )


def snapshot() -> dict[str, object]:
    memory, swap = memory_usage()
    try:
        load = os.getloadavg()[1]
    except OSError:
        load = None
    disk, inodes = filesystem_usage()
    return {
        "memory": memory,
        "swap": swap,
        "load": load,
        "cpus": os.cpu_count(),
        "disk": disk,
        "inodes": inodes,
        "sync": clock_sync(),
        "captured_at": int(time.time()),
    }


if __name__ == "__main__":
    print(json.dumps(snapshot(), allow_nan=False))  # noqa: T201
