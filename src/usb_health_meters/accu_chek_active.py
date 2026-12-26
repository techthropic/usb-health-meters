# SPDX-License-Identifier: MIT
"""Read-only driver for the Accu-Chek Active glucose meter (USB 173a:21cc, IEEE 11073-20601).

Protocol: docs/accu-chek-active-protocol.md. The meter starts the conversation; the computer
listens and answers. Nothing leaves for the meter unless `check_outgoing` allows it.
"""
from __future__ import annotations

import struct
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Protocol

from .common import Aborted, Download, Forbidden, ProtocolError, bcd, check_date, with_zone

DEVICE = "accu-chek-active"
CAPACITY = 500  # from the manual; when full, the meter drops the oldest reading by itself
VID, PID = 0x173A, 0x21CC
EP_OUT, EP_IN, PACKET = 0x01, 0x82, 64

# Meal marks, checked against the meter's screen. 0x724C covers two icons (whole apple and bell):
# the meter does not tell them apart over USB. The asterisk ("other") is not exported at all.
MEALS = {0x724C: "before_meal", 0x7250: "after_meal"}

ASSOC_REQUEST, ASSOC_RESPONSE, RELEASE_REQUEST = 0xE200, 0xE300, 0xE400
RELEASE_RESPONSE, ABORT, DATA = 0xE500, 0xE600, 0xE700
EVENT, EVENT_ACK, GET, GET_RESPONSE, ACTION, ACTION_RESPONSE = 0x0101, 0x0201, 0x0103, 0x0203, 0x0107, 0x0207
NOTI_CONFIG, NOTI_SEGMENT = 0x0D1C, 0x0D21
ACT_SEGMENT_INFO, ACT_TRANSFER = 0x0C0D, 0x0C1C
ALLOWED_ACTIONS = {ACT_SEGMENT_INFO, ACT_TRANSFER}  # 0x0C17 sets the clock: left out on purpose

CLASS_PMSTORE = 0x003D
ATTR_MODEL, ATTR_SPEC, ATTR_CLOCK = 0x0928, 0x092D, 0x0987
ATTR_USAGE, ATTR_LABEL = 0x097B, 0x0A58
SFLOAT_PLUS_INF, SFLOAT_MINUS_INF = 0x07FE, 0x0802
SFLOAT_RESERVED = {0x07FF, 0x0800, 0x0801}  # NaN, NRes and reserved: not measurements

# The meter does not go on without this answer. Fields from the standard; the system-id is
# arbitrary and is the one other clients already use with this family of meters.
ASSOCIATION_ANSWER = bytes.fromhex(
    "e300002c" "0003" "5079" "0026" "80000002" "8000" "80000000" "00000000" "80000000"
    "0008" "1234567800000000" "0000" "00000000" "00000000"
)
RELEASE = bytes.fromhex("e40000020000")


def u16(data: bytes, i: int) -> int:
    return struct.unpack_from(">H", data, i)[0]


def u32(data: bytes, i: int) -> int:
    return struct.unpack_from(">I", data, i)[0]


def check_outgoing(apdu: bytes) -> None:
    """Allowlist: association, reads, acknowledgements and release. Nothing else is ever sent."""
    if len(apdu) < 2:
        raise Forbidden(f"APDU too short: {apdu.hex()}")
    kind = u16(apdu, 0)
    if kind in (ASSOC_RESPONSE, RELEASE_REQUEST):
        return
    if kind != DATA or len(apdu) < 10:
        raise Forbidden(f"type not allowed: {apdu[:2].hex()}")
    choice = u16(apdu, 8)
    if choice in (EVENT_ACK, GET):
        return
    if choice == ACTION and len(apdu) >= 16 and u16(apdu, 14) in ALLOWED_ACTIONS:
        return
    raise Forbidden(f"operation not allowed: {apdu.hex()}")


def bcd_date(data: bytes) -> datetime:
    """cc yy mm dd hh mm ss, in BCD. The meter's local time, without a zone."""
    century, year, month, day, hour, minute, second = (bcd(b) for b in data[:7])
    return datetime(century * 100 + year, month, day, hour, minute, second)


class Transport(Protocol):
    def greet(self) -> None: ...
    def write(self, data: bytes) -> None: ...
    def read(self, timeout_ms: int) -> bytes | None: ...
    def close(self) -> None: ...


class UsbTransport:
    def __init__(self) -> None:
        import usb.core
        import usb.util

        self._usb, self._util = usb, usb.util
        self.dev = usb.core.find(idVendor=VID, idProduct=PID)
        if self.dev is None:
            raise ProtocolError(f"USB device {VID:04x}:{PID:04x} not found")
        self.dev.set_configuration()
        self._util.claim_interface(self.dev, 0)

    def greet(self) -> None:
        self.dev.ctrl_transfer(0x80, 0x00, 0, 0, 2, timeout=2000)  # standard USB GET_STATUS

    def write(self, data: bytes) -> None:
        self.dev.write(EP_OUT, data, timeout=5000)

    def read(self, timeout_ms: int) -> bytes | None:
        try:
            return bytes(self.dev.read(EP_IN, PACKET, timeout=timeout_ms))
        except self._usb.core.USBTimeoutError:
            return None

    def close(self) -> None:
        self._util.release_interface(self.dev, 0)
        self._util.dispose_resources(self.dev)


@dataclass
class Record:
    order: int
    measured: datetime | None
    value: int | None
    raw: bytes
    flag: str | None = None
    problem: str | None = None


@dataclass
class Segment:
    instance: int
    label: str = ""
    declared: int | None = None
    complete: bool = False
    records: list[Record] = field(default_factory=list)

    @property
    def is_glucose(self) -> bool:
        return self.label.lower().startswith("pmseggluc")

    @property
    def is_meal(self) -> bool:
        return self.label.lower().startswith("pmsegcmeal")


def decode_value(raw: int) -> tuple[int | None, str | None, str | None]:
    """(mg/dL, flag, problem). The value is an SFLOAT; the screen's Hi and Lo travel as infinities."""
    if raw == SFLOAT_PLUS_INF:
        return None, "high", None
    if raw == SFLOAT_MINUS_INF:
        return None, "low", None
    if raw == 0 or raw >> 11 or raw in SFLOAT_RESERVED:  # from 0x800 on, the mantissa is negative
        return None, None, f"unexpected SFLOAT: {raw:04x}"
    return raw, None, None


def decode_record(order: int, entry: bytes) -> Record:
    measured, problem = None, None
    try:
        measured = bcd_date(entry)
    except ValueError as e:
        problem = f"invalid date: {e}"
    value, flag, value_problem = decode_value(u16(entry, 8))
    return Record(order, measured, value, entry, flag, problem or value_problem)


class Session:
    def __init__(self, transport: Transport, log: Callable[[str, bytes], None] | None = None,
                 timeout_s: float = 15.0) -> None:
        self.t = transport
        self.log = log or (lambda _direction, _data: None)
        self.timeout_s = timeout_s
        self.invoke = 0
        self._pending = b""
        self.pmstore: int | None = None
        self.details: dict[str, str] = {}
        self.meter_clock: datetime | None = None
        self.pc_clock: datetime | None = None
        self.segments: list[Segment] = []

    def send(self, apdu: bytes) -> None:
        check_outgoing(apdu)
        self.log(">", apdu)
        self.t.write(apdu)

    def receive(self, waiting_for_association: bool = False) -> bytes:
        """One whole APDU. Reassembles packets; ignores empty ones and the repeated E2."""
        deadline = time.monotonic() + self.timeout_s
        while True:
            if len(self._pending) >= 4:
                total = 4 + u16(self._pending, 2)
                if len(self._pending) >= total:
                    apdu, self._pending = self._pending[:total], self._pending[total:]
                    self.log("<", apdu)
                    kind = u16(apdu, 0)
                    if kind == ABORT:
                        raise Aborted(apdu.hex())
                    if kind == ASSOC_REQUEST and not waiting_for_association:
                        continue
                    return apdu
            if time.monotonic() > deadline:
                raise TimeoutError("the meter does not answer")
            packet = self.t.read(1000)
            if packet:
                self._pending += packet

    def receive_answer(self, choice: int) -> bytes:
        apdu = self.receive()
        if u16(apdu, 0) != DATA or u16(apdu, 8) != choice:
            raise ProtocolError(f"expected {choice:04x}, got {apdu[:12].hex()}")
        if u16(apdu, 6) != self.invoke:
            raise ProtocolError(f"invoke-id {u16(apdu, 6)}, expected {self.invoke}")
        return apdu

    def associate(self) -> None:
        self.t.greet()
        apdu = self.receive(waiting_for_association=True)
        if u16(apdu, 0) != ASSOC_REQUEST:
            raise ProtocolError(f"expected E2 00, got {apdu[:4].hex()}")
        self.send(ASSOCIATION_ANSWER)
        config = self.receive()
        if u16(config, 0) != DATA or u16(config, 8) != EVENT or u16(config, 18) != NOTI_CONFIG:
            raise ProtocolError(f"expected the configuration, got {config[:24].hex()}")
        count, i = u16(config, 24), 28
        for _ in range(count):
            klass, handle, _attrs, size = struct.unpack_from(">HHHH", config, i)
            if klass == CLASS_PMSTORE:
                self.pmstore = handle
            i += 8 + size
        if self.pmstore is None:
            raise ProtocolError("the configuration has no PM-Store")
        self.invoke = u16(config, 6)
        self.send(struct.pack(">HHHHHHHIHHHH", DATA, 0x16, 0x14, self.invoke, EVENT_ACK, 0x0E,
                              0, 0, NOTI_CONFIG, 4, 0x4000, 0))

    def read_identity(self) -> None:
        self.invoke += 1
        self.send(struct.pack(">HHHHHHHHH", DATA, 0x0E, 0x0C, self.invoke, GET, 6, 0, 0, 0))
        apdu = self.receive_answer(GET_RESPONSE)
        i = 18
        for _ in range(u16(apdu, 14)):
            attr, size = u16(apdu, i), u16(apdu, i + 2)
            value = apdu[i + 4:i + 4 + size]
            i += 4 + size
            if attr == ATTR_MODEL:
                self.details["model"] = " ".join(_strings(value))
            elif attr == ATTR_CLOCK:
                try:
                    self.meter_clock = bcd_date(value)
                except ValueError:
                    self.meter_clock = None
            elif attr == ATTR_SPEC:
                self._read_spec(value)
        self.pc_clock = datetime.now().replace(microsecond=0)

    def _read_spec(self, value: bytes) -> None:
        i = 4
        for _ in range(u16(value, 0)):
            kind, _component, size = struct.unpack_from(">HHH", value, i)
            text = value[i + 6:i + 6 + size].decode("ascii", "replace").strip("\x00 ")
            i += 6 + size
            if kind == 5:  # kind 1 is the serial number: it is personal, so it is not kept
                self.details["firmware"] = text.split(":", 1)[-1].strip()

    def read_segments(self) -> None:
        self.invoke += 1
        self.send(struct.pack(">HHHHHHHHHHHH", DATA, 0x14, 0x12, self.invoke, ACTION, 0x0C, self.pmstore,
                              ACT_SEGMENT_INFO, 6, 1, 2, 0))
        apdu = self.receive_answer(ACTION_RESPONSE)
        count, i = u16(apdu, 18), 22
        for _ in range(count):
            instance, attrs, size = struct.unpack_from(">HHH", apdu, i)
            i += 6
            seg, j = Segment(instance), i
            for _ in range(attrs):
                attr, attr_size = u16(apdu, j), u16(apdu, j + 2)
                value = apdu[j + 4:j + 4 + attr_size]
                j += 4 + attr_size
                if attr == ATTR_USAGE:
                    seg.declared = u32(value, 0)
                elif attr == ATTR_LABEL:
                    seg.label = value[2:].decode("ascii", "replace").strip("\x00 ")
            i += size
            self.segments.append(seg)

    def transfer(self, seg: Segment) -> None:
        """Downloads one segment. If the meter aborts, what already arrived is kept."""
        self.invoke += 1
        self.send(struct.pack(">HHHHHHHHHH", DATA, 0x10, 0x0E, self.invoke, ACTION, 8, self.pmstore,
                              ACT_TRANSFER, 2, seg.instance))
        result = u16(self.receive_answer(ACTION_RESPONSE), 20)
        if result == 3:  # empty
            seg.complete = True
            return
        if result != 0:
            raise ProtocolError(f"segment {seg.instance}: error {result}")
        while True:
            data = self.receive()
            if u16(data, 0) != DATA or u16(data, 8) != EVENT or u16(data, 18) != NOTI_SEGMENT:
                raise ProtocolError(f"expected data, got {data[:24].hex()}")
            count, status, size = u32(data, 28), data[32], u16(data, 34)
            body = data[36:36 + size]
            if len(body) != size or (count and size % count):
                raise ProtocolError(f"inconsistent segment: {count} entries, {size} bytes")
            width = size // count if count else 0  # 10 here, 12 on the Accu-Chek Guide
            if count and width != 10:
                raise ProtocolError(f"{width}-byte records: this is not an Accu-Chek Active")
            for k in range(count):
                seg.records.append(decode_record(len(seg.records), body[k * width:(k + 1) * width]))
            self.send(struct.pack(">HHHHHHHI", DATA, 0x1E, 0x1C, u16(data, 6), EVENT_ACK, 0x16, self.pmstore,
                                  0xFFFFFFFF)
                      + struct.pack(">HH", NOTI_SEGMENT, 0x0C) + data[22:32] + b"\x00\x80")
            if status & 0x40:
                break
        seg.complete = seg.declared is None or seg.declared == len(seg.records)

    def release(self) -> None:
        """If only this fails, the data is still good: every packet was already acknowledged."""
        try:
            self.send(RELEASE)
            self.receive()
        except (TimeoutError, ProtocolError, OSError):
            pass


def _strings(value: bytes) -> list[str]:
    out, i = [], 0
    while i + 2 <= len(value):
        size = u16(value, i)
        out.append(value[i + 2:i + 2 + size].decode("ascii", "replace").strip("\x00 "))
        i += 2 + size
    return out


def to_download(s: Session, now: datetime | None = None, distrusted: frozenset[str] = frozenset()) -> Download:
    """Only the glucose segment: control-solution tests are not measurements of a person."""
    now = now or datetime.now()
    out = Download(DEVICE, CAPACITY, meter_clock=s.meter_clock, pc_clock=s.pc_clock, details=s.details)
    marks = {r.measured: u16(r.raw, 8) for seg in s.segments if seg.is_meal for r in seg.records if r.measured}
    glucose = [seg for seg in s.segments if seg.is_glucose]
    published = set()
    for seg in glucose:
        previous = None
        out.stored += len(seg.records)
        for r in seg.records:
            reason = (r.problem or check_date(r.measured, previous, now)
                      or ("was in the future when first read" if r.raw.hex() in distrusted else None))
            if reason or r.measured is None:
                out.quarantined.append({"order": r.order, "reason": reason, "raw": r.raw.hex()})
                continue
            previous = r.measured
            reading = {"device": DEVICE, "measured_at": with_zone(r.measured), "glucose_mg_dl": r.value}
            if r.flag:
                reading["flag"] = r.flag
            if meal := MEALS.get(marks.get(r.measured, 0)):
                reading["meal"] = meal
                published.add(r.measured)
            out.readings.append(reading)
    out.complete = bool(glucose) and all(seg.complete or seg.declared == 0 for seg in glucose)
    if unknown := len(marks.keys() - published):
        out.warnings.append(f"{unknown} meal marks not recognised")
    return out


def run(transport: Transport, log=None, info_only: bool = False, distrusted: frozenset[str] = frozenset(),
        **_: object) -> Download:
    s = Session(transport, log)
    problem = None
    try:
        s.associate()
        s.read_identity()
        if not info_only:
            s.read_segments()
            for seg in sorted(s.segments, key=lambda x: not x.is_glucose):
                if seg.declared != 0:
                    s.transfer(seg)
    except (TimeoutError, ProtocolError, OSError, struct.error, IndexError) as e:  # unplugged, or a cut message
        if not s.details and not s.segments:  # nothing useful arrived
            s.release()
            if isinstance(e, (struct.error, IndexError)):
                raise ProtocolError("a message arrived cut short") from e
            raise
        problem = f"session cut short: {type(e).__name__}"
        print(problem, file=sys.stderr)
    s.release()
    out = to_download(s, distrusted=distrusted)
    if problem:
        out.warnings.append(problem)
    return out
