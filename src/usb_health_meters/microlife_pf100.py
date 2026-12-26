# SPDX-License-Identifier: MIT
"""Read-only driver for the Microlife PF100 peak flow and FEV1 meter (USB 04b4:5500).

Protocol: docs/microlife-pf100-protocol.md. It can send three commands: ping, read the clock and
download. The commands that erase the memory (2d) or write to the meter (3f) are not even defined.

Linux binds the meter to `cypress_m8` as /dev/ttyUSB*, which does not speak this protocol: the
driver is detached during the session and given back afterwards.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Callable, Protocol

from .common import Download, Forbidden, ProtocolError, bcd, check_date, with_zone

DEVICE = "microlife-pf100"
CAPACITY = 240  # from the manual; when full, it drops the oldest reading and beeps when turned on
CLEAR_FROM = 200  # how a rolled-over memory looks over USB is unknown, so warn before that
VID, PID = 0x04B4, 0x5500  # generic Cypress bridge: other products use it too
EP_OUT, EP_IN, REPORT = 0x02, 0x81, 8
PING, CLOCK, READINGS = 0x2C, 0x2E, 0x2F
ALLOWED = {PING, CLOCK, READINGS}
END = b"\x7dOK"
RECORD = 12
DRAIN_S, ANSWER_S = 10.0, 30.0  # a full memory takes about 6 s; another product might never stop
MAX_PEF = 900  # range in the manual; the screen shows Hi above it


def frame(command: int) -> bytes:
    """8-byte report with 3 valid bytes. The allowlist lives here, in one place."""
    if command not in ALLOWED:
        raise Forbidden(f"command not allowed: {command:02x}")
    return bytes([0x03, command, 0x7B, 0x7D, 0, 0, 0, 0])


class Transport(Protocol):
    def write(self, report: bytes) -> None: ...
    def read(self, timeout_s: float) -> bytes | None: ...
    def close(self) -> None: ...


class UsbTransport:
    def __init__(self) -> None:
        import usb.core
        import usb.util

        self._usb, self._util = usb, usb.util
        self.dev = usb.core.find(idVendor=VID, idProduct=PID)
        if self.dev is None:
            raise ProtocolError(f"USB device {VID:04x}:{PID:04x} not found")
        self._give_back = self.dev.is_kernel_driver_active(0)
        if self._give_back:
            self.dev.detach_kernel_driver(0)
        self._util.claim_interface(self.dev, 0)

    def write(self, report: bytes) -> None:
        self.dev.write(EP_OUT, report, timeout=1000)

    def read(self, timeout_s: float) -> bytes | None:
        try:  # in libusb, 0 means wait forever
            return bytes(self.dev.read(EP_IN, REPORT, timeout=max(int(timeout_s * 1000), 50)))
        except self._usb.core.USBTimeoutError:
            return None

    def close(self) -> None:
        self._util.release_interface(self.dev, 0)
        self._util.dispose_resources(self.dev)
        if self._give_back:
            self.dev.attach_kernel_driver(0)


def payload(report: bytes) -> bytes:
    """The low nibble of the first byte says how many bytes count; the rest is stale buffer."""
    if not report or report[0] >> 4 != 0xF:
        raise ProtocolError(f"expected an answer, got {report.hex()}: is this a PF100?")
    return report[1:1 + (report[0] & 0x0F)]


class Session:
    def __init__(self, t: Transport, log: Callable[[str, bytes], None] | None = None, timeout_s: float = 3.0) -> None:
        self.t, self.timeout_s = t, timeout_s
        self.log = log or (lambda _direction, _data: None)

    def ask(self, command: int) -> bytes:
        limit = time.monotonic() + DRAIN_S
        while self.t.read(0):  # drop whatever was left from before
            if time.monotonic() > limit:
                raise ProtocolError("it does not stop talking: is this a PF100?")
        report = frame(command)
        self.log(">", report)
        self.t.write(report)
        data, deadline, limit = b"", time.monotonic() + self.timeout_s, time.monotonic() + ANSWER_S
        while time.monotonic() < min(deadline, limit):
            r = self.t.read(0.5)
            if not r:
                continue
            deadline = time.monotonic() + self.timeout_s  # silence, not total: a full memory takes about 6 s
            self.log("<", r)
            data += payload(r)
            if data.endswith(END):
                if data[0] != command:
                    raise ProtocolError(f"answer to another command: {data[:4].hex()}")
                return data[:-2]
        raise TimeoutError(f"no complete answer to {command:02x}")


def decode_record(e: bytes) -> tuple[datetime, int, float]:
    """2F 7B yy mm dd hh mi PP PP FF FF 7D. PEF and FEV1 in BCD, low byte first."""
    if len(e) != RECORD or e[:2] != bytes([READINGS, 0x7B]) or e[11] != 0x7D:
        raise ValueError("record with an unexpected shape")
    measured = datetime(2000 + bcd(e[2]), bcd(e[3]), bcd(e[4]), bcd(e[5]), bcd(e[6]))
    return measured, bcd(e[8]) * 100 + bcd(e[7]), (bcd(e[10]) * 100 + bcd(e[9])) / 100  # one division: 3 + 0.28 is not 3.28


def to_download(data: bytes, now: datetime | None = None, distrusted: frozenset[str] = frozenset()) -> Download:
    now = now or datetime.now()
    out = Download(DEVICE, CAPACITY)
    if data != bytes([READINGS, 0x7B, 0x7D]):  # that is an empty memory
        if len(data) % RECORD:
            raise ProtocolError(f"{len(data)} bytes do not make {RECORD}-byte records")
        out.stored = len(data) // RECORD
    previous = None
    for order in range(out.stored):
        e = data[order * RECORD:(order + 1) * RECORD]
        reason = None
        try:
            measured, pef, fev1 = decode_record(e)
            reason = check_date(measured, previous, now)
            if not reason and e.hex() in distrusted:
                reason = "was in the future when first read"
        except ValueError as err:
            reason = str(err)
        if not reason:
            previous = measured
            if pef > MAX_PEF:  # how the screen's Hi travels over USB is unknown
                reason = f"PEF out of range, maybe Hi: {pef}"
        if reason:
            out.quarantined.append({"order": order, "reason": reason, "raw": e.hex()})
            continue
        out.readings.append({"device": DEVICE, "measured_at": with_zone(measured), "pef_l_min": pef, "fev1_l": fev1})
    if out.stored >= CLEAR_FROM:
        out.warnings.append(f"memory almost full ({out.stored} of {CAPACITY}): check that your readings are safe, "
                            "then clear it by hand")
    out.complete = True
    return out


def run(t: Transport, log=None, info_only: bool = False, power_on_s: float = 20.0,
        distrusted: frozenset[str] = frozenset()) -> Download:
    s = Session(t, log)
    deadline = time.monotonic() + power_on_s
    while True:  # the meter must be switched on: keep pinging meanwhile
        try:
            s.ask(PING)
            break
        except TimeoutError:
            if time.monotonic() > deadline:
                raise TimeoutError("no answer: switch the meter on with its ON/OFF button") from None
    r = s.ask(CLOCK)
    pc_clock = datetime.now().replace(microsecond=0)
    try:
        meter_clock = datetime(2000 + bcd(r[2]), bcd(r[3]), bcd(r[4]), bcd(r[5]), bcd(r[6]), bcd(r[7]))
    except (ValueError, IndexError):
        meter_clock = None
    out = Download(DEVICE, CAPACITY) if info_only else to_download(s.ask(READINGS), distrusted=distrusted)
    out.meter_clock, out.pc_clock = meter_clock, pc_clock
    return out
