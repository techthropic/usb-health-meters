# SPDX-License-Identifier: MIT
"""Publishes readings over MQTT, with Home Assistant discovery. Contract: docs/home-assistant.md.

- `usb-health-meters/<device>/reading`: QoS 1, not retained, the whole memory on every connection.
- `usb-health-meters/<device>/latest`: QoS 1, retained, only the newest one. It never goes back.
- `usb-health-meters/<device>/recent`: QoS 1, retained, the last 30 with their real dates, for dashboards.

A reading counts as sent only when the broker acknowledges it.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Protocol

from . import store

NAMES = {"accu-chek-active": ("Accu-Chek Active", "Roche"), "microlife-pf100": ("Microlife PF100", "Microlife")}
RECENT = 30  # Home Assistant does not record attributes over 16 KiB: 30 readings are about 4
# No state_class: statistics would file each value under the time of the download, not of the measurement.
SENSORS = {
    "accu-chek-active": {
        "glucose_mg_dl": {"name": "Glucose", "unit_of_measurement": "mg/dL",
                          "device_class": "blood_glucose_concentration"},
    },
    "microlife-pf100": {
        "pef_l_min": {"name": "Peak flow", "unit_of_measurement": "L/min", "icon": "mdi:lungs"},
        "fev1_l": {"name": "FEV1", "unit_of_measurement": "L", "icon": "mdi:lungs",
                   "suggested_display_precision": 2},
    },
}


class PublishError(RuntimeError):
    pass


def config_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "usb-health-meters/mqtt.env"


def load_config(path: Path | None = None) -> dict[str, str]:
    path = path or config_path()
    data = {"MQTT_PORT": "1883", "MQTT_BASE": "usb-health-meters", "MQTT_DISCOVERY": "homeassistant"}
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        raise PublishError(f"{path} does not exist") from None
    for line in lines:
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip().strip("'\"")
    if not data.get("MQTT_HOST"):
        raise PublishError(f"MQTT_HOST is missing in {path}")
    if not data["MQTT_PORT"].isdigit():
        raise PublishError(f"MQTT_PORT is not a number in {path}")
    return data


class Broker(Protocol):
    def publish(self, topic: str, payload: str, retain: bool = False) -> None: ...


class PahoBroker:
    """Real connection. If the broker restarts, it reconnects and retries for up to `timeout_s`."""

    def __init__(self, config: dict[str, str], client_id: str, timeout_s: float = 60.0) -> None:
        import paho.mqtt.client as mqtt

        self.timeout_s = timeout_s
        self.rejected: str | None = None
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        if config.get("MQTT_USER"):
            self.c.username_pw_set(config["MQTT_USER"], config.get("MQTT_PASS"))
        self.c.reconnect_delay_set(1, 5)
        self.c.on_connect = self._on_connect
        self.c.connect_async(config["MQTT_HOST"], int(config["MQTT_PORT"]), keepalive=30)
        self.c.loop_start()

    def _on_connect(self, _c, _u, _f, code, _p) -> None:
        self.rejected = str(code) if code.is_failure else None

    def publish(self, topic: str, payload: str, retain: bool = False) -> None:
        deadline = time.monotonic() + self.timeout_s
        while time.monotonic() < deadline:
            if self.c.is_connected():
                try:
                    info = self.c.publish(topic, payload, qos=1, retain=retain)
                    info.wait_for_publish(timeout=10)
                    if info.is_published():
                        return
                except (RuntimeError, ValueError):
                    pass
            time.sleep(0.2)
        raise PublishError(f"broker refused the connection: {self.rejected}" if self.rejected
                           else "the broker did not acknowledge in time")

    def close(self) -> None:
        self.c.loop_stop()
        self.c.disconnect()


def discovery(device: str, base: str, prefix: str) -> dict[str, dict]:
    """Topic -> Home Assistant discovery message."""
    name, maker = NAMES[device]
    uid = "usb_health_meters_" + device.replace("-", "_")
    common = {
        "state_topic": f"{base}/{device}/latest",
        "device": {"identifiers": [uid], "name": name, "manufacturer": maker},
        "origin": {"name": "usb-health-meters"},
    }
    out = {}
    for key, sensor in SENSORS[device].items():
        out[f"{prefix}/sensor/{uid}/{key}/config"] = {
            **common, **sensor, "unique_id": f"{uid}_{key}",
            "value_template": f"{{{{ value_json.{key} }}}}",  # Hi and Lo carry null: the sensor shows unknown
            "json_attributes_topic": f"{base}/{device}/latest",
        }
    out[f"{prefix}/sensor/{uid}/measured_at/config"] = {
        **common, "name": "Measured at", "device_class": "timestamp", "unique_id": f"{uid}_measured_at",
        "value_template": "{{ value_json.measured_at }}",
    }
    out[f"{prefix}/sensor/{uid}/recent/config"] = {
        **common, "name": "Recent readings", "icon": "mdi:history", "unique_id": f"{uid}_recent",
        "state_topic": f"{base}/{device}/recent", "value_template": "{{ value_json.readings | count }}",
        "json_attributes_topic": f"{base}/{device}/recent", "entity_category": "diagnostic",
    }
    return out


def publish(broker: Broker, device: str, readings: list[dict], complete: bool, config: dict[str, str],
            directory: Path | None = None, remember: bool = True) -> bool:
    """Sends the whole memory; returns whether there was a new latest reading.

    `latest` only goes out after a complete download: a partial one may be missing the newest reading.
    It is sent again even when it is not new, in case the broker lost it. It never goes back.
    """
    base = config["MQTT_BASE"]
    if config["MQTT_DISCOVERY"].lower() not in ("", "off", "no", "0"):
        for topic, message in discovery(device, base, config["MQTT_DISCOVERY"]).items():
            broker.publish(topic, json.dumps(message), retain=True)
    for r in (store.queued(device, directory) if remember else []) or readings:
        broker.publish(f"{base}/{device}/reading", json.dumps(r))
    if remember:
        store.queue_done(device, directory)
    if not (readings and complete):
        return False
    newest, target = readings[-1], f"{config.get('MQTT_HOST')}:{config.get('MQTT_PORT')}/{base}"
    sent = store.last_sent(device, directory)
    known = sent["reading"] if sent and sent["target"] == target else None
    if known and store.local_time(newest) < store.local_time(known):
        return False
    broker.publish(f"{base}/{device}/latest", json.dumps(newest), retain=True)
    # From the file: the meter may have been cleared, and the charts must not empty with it.
    history = (store.load(device, directory) if remember else []) or readings
    recent = [{k: v for k, v in r.items() if k != "device"} for r in history[-RECENT:]]
    broker.publish(f"{base}/{device}/recent", json.dumps({"readings": recent}), retain=True)
    if remember:
        store.save_sent(newest, device, target, directory)
    return known is None or store.identity(newest) != store.identity(known) or newest.get("meal") != known.get("meal")
