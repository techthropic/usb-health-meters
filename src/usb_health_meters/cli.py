# SPDX-License-Identifier: MIT
"""Command line: `info`, `read` and `auto`. Nothing here can write to a meter."""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

from . import accu_chek_active, microlife_pf100, mqtt, store
from .common import Download, ProtocolError

DRIVERS = {d.DEVICE: d for d in (accu_chek_active, microlife_pf100)}
COLUMNS = {
    accu_chek_active.DEVICE: ["measured_at", "glucose_mg_dl", "flag", "meal"],
    microlife_pf100.DEVICE: ["measured_at", "pef_l_min", "fev1_l"],
}


def wait_for(driver, seconds: float):
    deadline = time.monotonic() + seconds
    while True:
        try:
            return driver.UsbTransport()
        except (ProtocolError, OSError):  # USBError is an OSError: the meter may still be enumerating
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


def session(driver, wait: float, power_on: float, info_only: bool = False, log=None) -> Download:
    """Two attempts: right after another session, the meter sometimes does not start the next one."""
    for attempt in (1, 2):
        t = wait_for(driver, wait)
        try:
            return driver.run(t, log, info_only=info_only, power_on_s=power_on,
                              distrusted=store.distrusted(driver.DEVICE))
        except TimeoutError:
            if attempt == 2 or driver is microlife_pf100:  # the PF100 already waited for its own button
                raise
        finally:
            try:
                t.close()
            except OSError as e:  # already unplugged, or the serial driver did not come back: the data is fine
                print(f"closing the USB device: {e}", file=sys.stderr)
        time.sleep(5)
    raise AssertionError("unreachable")


def clock_text(d: Download) -> str:
    if d.clock_offset is None:
        return "clock not readable"
    return f"clock {int(d.clock_offset.total_seconds()):+d} s"


def warnings(d: Download) -> list[str]:
    out = list(d.warnings)
    if d.clock_offset is not None and abs(d.clock_offset) > timedelta(minutes=5):
        out.append("the meter's clock is wrong: set it on the meter before measuring")
    if d.quarantined:
        out.append(f"{len(d.quarantined)} readings set aside because they cannot be trusted, kept in "
                   f"{store.set_aside_path(d.device).name}")
    if not d.complete:
        out.append("incomplete download")
    return out


def notify(title: str, text: str, urgent: bool = False) -> None:
    """Desktop notification, if possible: nobody sees the output of an automatic run."""
    env = dict(os.environ)
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{os.getuid()}/bus")
    try:
        subprocess.run(["notify-send", "-u", "critical" if urgent else "normal", title, text],
                       env=env, timeout=5, check=False, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


def show(d: Download, form: str) -> None:
    columns = COLUMNS[d.device]
    if form == "json":
        json.dump(d.readings, sys.stdout, indent=1)
        print()
    elif form == "csv":
        w = csv.DictWriter(sys.stdout, columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(d.readings)
    else:
        rows = [columns] + [["" if r.get(c) is None else str(r[c]) for c in columns] for r in d.readings]
        widths = [max(len(row[i]) for row in rows) for i in range(len(columns))]
        for row in rows:
            print("  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip())
    sys.stdout.flush()  # the summary goes to stderr: keep the order


def save(d: Download) -> int:
    store.keep_set_aside(d.device, d.quarantined)
    return store.merge(d.device, d.readings)


def publish(d: Download, remember: bool = True) -> bool:
    if remember:
        store.queue(d.device, d.readings)
    config = mqtt.load_config()
    broker = mqtt.PahoBroker(config, f"usb-health-meters-{d.device}")
    try:
        return mqtt.publish(broker, d.device, d.readings, d.complete, config, remember=remember)
    finally:
        broker.close()


def cmd_info(args) -> int:
    d = session(DRIVERS[args.device], args.wait, args.power_on, info_only=True)
    print(" · ".join([d.device, *(f"{k} {v}" for k, v in d.details.items()), clock_text(d)]))
    return 0


def cmd_read(args) -> int:
    log = None
    if args.raw_log:
        f = os.fdopen(os.open(args.raw_log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w")
        os.fchmod(f.fileno(), 0o600)  # it may have existed with other permissions

        def log(direction: str, data: bytes) -> None:
            f.write(f"{direction} {data.hex()}\n")
            f.flush()

        print("the raw log contains your readings and the serial number: do not share it as is", file=sys.stderr)
    d = session(DRIVERS[args.device], args.wait, args.power_on, log=log)
    new, unsaved = None, None
    if not args.no_save:
        try:
            new = save(d)
        except (OSError, ValueError) as e:  # disk full, or a damaged file: still show what was read
            unsaved = e
    show(d, args.format)
    saved = "" if new is None else f", {new} new"
    print(f"{len(d.readings)} readings{saved}, {d.stored} of {d.capacity} in memory, {clock_text(d)}", file=sys.stderr)
    for q in d.quarantined:
        print(f"set aside: record {q['order']}: {q['reason']}", file=sys.stderr)
    for w in warnings(d):
        if not (args.no_save and "kept in" in w):
            print(f"warning: {w}", file=sys.stderr)
    if unsaved:
        print(f"error: the readings were NOT saved ({unsaved}): do not clear the meter", file=sys.stderr)
        return 1
    if args.mqtt:
        moved = publish(d, remember=not args.no_save)
        print(f"published, {'with' if moved else 'without'} a new latest reading", file=sys.stderr)
    return 0 if d.complete else 1


def cmd_auto(args) -> int:
    """What runs when the meter is plugged in. No health values in its output: it goes to the journal."""
    title = mqtt.NAMES[args.device][0]
    try:
        d = session(DRIVERS[args.device], args.wait, args.power_on)
    except (ProtocolError, TimeoutError, OSError) as e:
        print(f"could not read: {type(e).__name__}", file=sys.stderr)
        notify(title, "Could not be read. Switch it on, unplug it and plug it back in.", True)
        return 1
    try:
        new, notes = save(d), warnings(d)
    except (OSError, ValueError) as e:  # not the message: it could quote a damaged line, with its values
        print(f"read, but not saved: {type(e).__name__}", file=sys.stderr)
        notify(title, "It was read, but the readings could NOT be saved. Do not clear the meter.", True)
        return 1
    sent = "not sent (MQTT not configured)"
    failed = False
    if mqtt.config_path().exists():
        try:
            publish(d)
            sent = "sent over MQTT"
        except (mqtt.PublishError, OSError, ValueError) as e:
            failed, sent = True, "saved here, but NOT sent over MQTT"
            print(f"not published: {e}", file=sys.stderr)
    print(f"{len(d.readings)} readings, {new} new, {sent}, {clock_text(d)}. {'; '.join(notes)}")
    text = f"{len(d.readings)} readings, {new} new, {sent}."
    if notes:
        text += " ⚠ " + "; ".join(notes) + "."
    notify(title, text + " You can unplug it.", bool(notes) or failed)
    return 1 if failed or not d.complete else 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="usb-health-meters",
                                 description="Read USB health meters without the vendor's software. Read-only.")
    sub = ap.add_subparsers(dest="command", required=True)
    for name, func, text in (("info", cmd_info, "model and clock, without downloading readings"),
                             ("read", cmd_read, "download, show and save the readings"),
                             ("auto", cmd_auto, "what the system runs when a meter is plugged in")):
        p = sub.add_parser(name, help=text)
        p.set_defaults(func=func)
        p.add_argument("device", choices=sorted(DRIVERS))
        p.add_argument("--wait", type=float, default=20, metavar="S", help="seconds to wait for the USB device")
        p.add_argument("--power-on", type=float, default=60, metavar="S",
                       help="seconds to wait for the PF100 to be switched on")
        if name == "read":
            p.add_argument("--format", choices=("table", "json", "csv"), default="table")
            p.add_argument("--mqtt", action="store_true", help="also publish, using mqtt.env")
            p.add_argument("--no-save", action="store_true", help="do not keep a local copy")
            p.add_argument("--raw-log", type=Path, metavar="FILE", help="save the raw USB conversation")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    os.umask(0o077)
    try:
        return args.func(args)
    except (ProtocolError, TimeoutError, mqtt.PublishError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        if isinstance(e, OSError) and getattr(e, "errno", None) == 13:
            print("no permission on the USB device: install the udev rule (see the README)", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
