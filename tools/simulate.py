#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Try the whole path without owning a meter: made-up readings through the real driver, screen, MQTT and Home Assistant.

    python3 tools/simulate.py accu-chek-active                         # just show them
    python3 tools/simulate.py microlife-pf100 --mqtt --host localhost  # and publish them

It keeps nothing on disk and does not read your settings. Point it at a TEST broker: on your real one it would replace
your latest reading with an invented one. `--clean` removes from the broker everything it published.
"""
import argparse
import datetime as dt
import getpass
import math
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from fakes import FakeActive, FakePF100, blow, entry  # noqa: E402

from usb_health_meters import accu_chek_active, cli, microlife_pf100, mqtt  # noqa: E402


def glucose(days: int, high: bool) -> FakeActive:
    readings, marks = [], []
    today = dt.datetime.now().replace(minute=0, second=0, microsecond=0)
    for i in range(days * 2):
        t = (today - dt.timedelta(days=days - i // 2)).replace(hour=7 if i % 2 == 0 else 14, minute=(i * 7) % 60)
        value = round(96 + 6 * math.sin(i)) if i % 2 == 0 else round(128 + 12 * math.sin(i * 1.3))
        when = (t.year, t.month, t.day, t.hour, t.minute, 0)
        readings.append(entry(*when, value))
        marks.append(entry(*when, 0x724C if i % 2 == 0 else 0x7250))
    if high:
        t = dt.datetime.now() - dt.timedelta(minutes=5)
        readings.append(entry(t.year, t.month, t.day, t.hour, t.minute, 0, accu_chek_active.SFLOAT_PLUS_INF))
    meter = FakeActive(readings, marks)
    meter.clock = dt.datetime.now().timetuple()[:6]
    return meter


def breath(days: int) -> FakePF100:
    today, records = dt.datetime.now(), b""
    for i in range(days):
        t = today - dt.timedelta(days=days - i)
        pef = round(455 + 25 * math.sin(i * 0.9))
        records += blow(t.year - 2000, t.month, t.day, 7, (i * 11) % 60, pef, round(pef / 142, 2))
    meter = FakePF100(records)
    meter.clock = f"{today:%y%m%d%H%M%S}"
    return meter


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("device", choices=sorted(cli.DRIVERS))
    ap.add_argument("--days", type=int, default=10)
    ap.add_argument("--high", action="store_true", help="end with a Hi reading (glucose only)")
    ap.add_argument("--mqtt", action="store_true")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", default="1883")
    ap.add_argument("--user", help="if the broker asks for one; the password is asked for")
    ap.add_argument("--clean", action="store_true", help="remove its retained messages from the broker, and leave")
    a = ap.parse_args()
    config = {"MQTT_HOST": a.host, "MQTT_PORT": a.port, "MQTT_BASE": "usb-health-meters", "MQTT_DISCOVERY": "homeassistant"}
    if a.user:
        config.update(MQTT_USER=a.user, MQTT_PASS=getpass.getpass("broker password: "))
    if a.clean:
        broker = mqtt.PahoBroker(config, "usb-health-meters-simulator")
        base = f"{config['MQTT_BASE']}/{a.device}"
        for topic in (*mqtt.discovery(a.device, config["MQTT_BASE"], "homeassistant"), f"{base}/latest", f"{base}/recent"):
            broker.publish(topic, "", retain=True)
        broker.close()
        print("removed")
        return 0
    if a.days < 1 or a.days > 200:
        ap.error("--days goes from 1 to 200")
    if a.device == accu_chek_active.DEVICE:
        accu_chek_active.UsbTransport = lambda: glucose(a.days, a.high)
    else:
        microlife_pf100.UsbTransport = lambda: breath(a.days)
    mqtt.load_config = lambda: config
    with tempfile.TemporaryDirectory() as folder:
        os.environ["XDG_DATA_HOME"] = folder
        print("SIMULATED METER: every value is made up", file=sys.stderr)
        return cli.main(["read", a.device, "--no-save", *(["--mqtt"] if a.mqtt else [])])


if __name__ == "__main__":
    sys.exit(main())
