# SPDX-License-Identifier: MIT
"""Local copy of the readings, one JSON object per line. Health data: only you can read it (0600)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .common import FUTURE


def data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "usb-health-meters"


def identity(reading: dict) -> str:
    """Device, local time and values.

    The UTC offset does not count: it comes from this computer, and travelling would duplicate everything.
    A meal mark can be added later on the meter, so it does not count either. The PF100 only stores
    minutes: two identical blows in the same minute are kept as one.
    """
    fixed = {k: v for k, v in reading.items() if k != "meal"}
    return json.dumps({**fixed, "measured_at": local_time(reading)}, sort_keys=True)


def local_time(reading: dict) -> str:
    """What the meter's screen said. ISO text of fixed width, so it also sorts and compares."""
    return reading["measured_at"][:19]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def load(device: str, directory: Path | None = None) -> list[dict]:
    path = (directory or data_dir()) / f"{device}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def merge(device: str, readings: list[dict], directory: Path | None = None) -> int:
    """Adds what is new and returns how many. Nothing is ever removed, even if the meter was cleared."""
    known = {identity(r): r for r in load(device, directory)}
    before = len(known)
    for r in readings:
        key = identity(r)
        known[key] = {**r, **known.get(key, {}), **({"meal": r["meal"]} if "meal" in r else {})}
    ordered = sorted(known.values(), key=local_time)
    _write((directory or data_dir()) / f"{device}.jsonl",
           "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ordered))
    return len(known) - before


def set_aside_path(device: str) -> Path:
    return data_dir() / f"{device}.set-aside.jsonl"


def keep_set_aside(device: str, records: list[dict]) -> None:
    """Records that cannot be trusted are kept too, with their raw bytes: the meter may be cleared later."""
    if not records:
        return
    path = set_aside_path(device)
    known = [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []
    seen = {k["raw"] for k in known}
    for r in records:
        if r["raw"] not in seen:
            seen.add(r["raw"])
            known.append({"reason": r["reason"], "raw": r["raw"]})
    _write(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in known))


def distrusted(device: str) -> frozenset[str]:
    """Raw records that were in the future when first read.

    When that day comes the date stops looking impossible, but it is still wrong, and it would push out every
    good reading after it. If it was this computer's clock that was wrong, delete the set-aside file.
    """
    path = set_aside_path(device)
    try:
        known = [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []
    except ValueError:  # damaged: saving will report it, after the meter has been read
        return frozenset()
    return frozenset(k["raw"] for k in known if k["reason"].startswith(FUTURE))


def queue(device: str, readings: list[dict]) -> None:
    """Notes what has to be sent, before trying: if it fails and the meter is cleared, it still goes out next time."""
    merge(f"{device}.unsent", readings)


def queued(device: str, directory: Path | None = None) -> list[dict]:
    return load(f"{device}.unsent", directory)


def queue_done(device: str, directory: Path | None = None) -> None:
    ((directory or data_dir()) / f"{device}.unsent.jsonl").unlink(missing_ok=True)


def last_sent(device: str, directory: Path | None = None) -> dict | None:
    """{"target": where, "reading": what} of the last `latest`, or None."""
    path = (directory or data_dir()) / f"{device}.latest.json"
    return json.loads(path.read_text()) if path.exists() else None


def save_sent(reading: dict, device: str, target: str, directory: Path | None = None) -> None:
    _write((directory or data_dir()) / f"{device}.latest.json",
           json.dumps({"target": target, "reading": reading}, ensure_ascii=False))
