# SPDX-License-Identifier: MIT
"""Meters that only exist in memory. Every value is made up."""
import struct

from usb_health_meters import accu_chek_active as ac
from usb_health_meters import microlife_pf100 as pf

E2 = bytes.fromhex("e2000032") + bytes(50)  # its content is not interpreted, only its length


def bcd_date(y, m, d, h, mi, s):
    return bytes.fromhex(f"{y:04d}{m:02d}{d:02d}{h:02d}{mi:02d}{s:02d}00")


def entry(y, m, d, h, mi, s, value):
    return bcd_date(y, m, d, h, mi, s) + struct.pack(">H", value)


class FakeActive:
    """Splits APDUs into 64-byte packets, with empty packets and repeated E2, like the real one."""

    clock = (2026, 1, 5, 19, 0, 0)

    def __init__(self, glucose, meals=(), abort=False, declared=None):
        self.sent, self.queue, self.acks = [], [b"", b"", E2], []
        self.segments = {0: (b"PMSegGluc ", list(glucose)), 1: (b"PMSegCtrl ", []), 3: (b"PMSegCMeal ", list(meals))}
        self.abort, self.declared = abort, len(glucose) if declared is None else declared

    def greet(self):
        pass

    def close(self):
        pass

    def read(self, _timeout_ms):
        return self.queue.pop(0) if self.queue else None

    def _push(self, apdu):
        self.queue += [apdu[i:i + 64] for i in range(0, len(apdu), 64)]

    @staticmethod
    def _data(invoke, choice, body):
        inner = struct.pack(">HHH", invoke, choice, len(body)) + body
        return struct.pack(">HHH", ac.DATA, len(inner) + 2, len(inner)) + inner

    def write(self, d):
        self.sent.append(d)
        kind = ac.u16(d, 0)
        if kind == ac.ASSOC_RESPONSE:
            self._push(E2)
            objects = struct.pack(">HHHH", ac.CLASS_PMSTORE, 5, 0, 4) + bytes(4)
            body = struct.pack(">HIHHHHH", 0, 0, ac.NOTI_CONFIG, 6 + len(objects), 0x4040, 1, len(objects)) + objects
            self._push(self._data(2, ac.EVENT, body))
        elif kind == ac.RELEASE_REQUEST:
            self._push(bytes.fromhex("e50000020000"))
        elif kind == ac.DATA:
            self._answer(d, ac.u16(d, 6), ac.u16(d, 8))

    def _answer(self, d, invoke, choice):
        if choice == ac.EVENT_ACK and ac.u16(d, 18) == ac.NOTI_SEGMENT:
            self.acks.append(d)
        elif choice == ac.GET:
            def text(t):
                return struct.pack(">H", len(t)) + t

            spec = struct.pack(">HH", 2, 0)
            for number, t in ((1, b"SN: X000000"), (5, b"FW: V02.04")):
                spec += struct.pack(">HHH", number, 0, len(t)) + t
            attrs = b"".join(struct.pack(">HH", a, len(v)) + v for a, v in (
                (ac.ATTR_MODEL, text(b"Roche ") + text(b"2102")), (ac.ATTR_SPEC, spec),
                (ac.ATTR_CLOCK, bcd_date(*self.clock))))
            self._push(self._data(invoke, ac.GET_RESPONSE, struct.pack(">HHH", 0, 3, len(attrs)) + attrs))
        elif choice == ac.ACTION and ac.u16(d, 14) == ac.ACT_SEGMENT_INFO:
            listing = b""
            for number, (label, entries) in self.segments.items():
                attrs = struct.pack(">HHI", ac.ATTR_USAGE, 4, self.declared if number == 0 else len(entries)) \
                    + struct.pack(">HHH", ac.ATTR_LABEL, len(label) + 2, len(label)) + label
                listing += struct.pack(">HHH", number, 2, len(attrs)) + attrs
            self._push(self._data(invoke, ac.ACTION_RESPONSE, struct.pack(
                ">HHHHH", 5, ac.ACT_SEGMENT_INFO, 4 + len(listing), len(self.segments), len(listing)) + listing))
        elif choice == ac.ACTION and ac.u16(d, 14) == ac.ACT_TRANSFER:
            self._transfer(invoke, ac.u16(d, 18))

    def _transfer(self, invoke, number):
        entries = self.segments[number][1]
        result = 0 if entries else 3
        self._push(self._data(invoke, ac.ACTION_RESPONSE, struct.pack(">HHHHH", 5, ac.ACT_TRANSFER, 4, number, result)))
        if result:
            return
        if self.abort:
            self._push(self._packet(number, entries[:1], 0x80, 0))
            self._push(bytes.fromhex("e60000020000"))
            return
        chunks = [entries[i:i + 2] for i in range(0, len(entries), 2)]
        for i, chunk in enumerate(chunks):
            status = (0x80 if i == 0 else 0) | (0x40 if i == len(chunks) - 1 else 0)
            self._push(self._packet(number, chunk, status, i))

    def _packet(self, number, entries, status, i):
        body = b"".join(entries)
        d = struct.pack(">HIIBBH", number, i * 2, len(entries), status, 0, len(body)) + body
        return self._data(0x20 + i, ac.EVENT, struct.pack(">HIHH", 5, 0xFFFFFFFF, ac.NOTI_SEGMENT, len(d)) + d)


def blow(y, m, d, h, mi, pef, fev1):
    """A PF100 record: BCD, low byte first."""
    p, f = f"{pef:04d}", f"{round(fev1 * 100):04d}"
    return bytes.fromhex(f"2f7b{y:02d}{m:02d}{d:02d}{h:02d}{mi:02d}{p[2:]}{p[:2]}{f[2:]}{f[:2]}7d")


def reports(body):
    """8-byte reports with stale buffer at the end, like the real one."""
    chunks = [body[i:i + 7] for i in range(0, len(body), 7)]
    return [bytes([0xF0 | len(c)]) + c + b"\xaa" * (7 - len(c)) for c in chunks]


class FakePF100:
    clock = "260105201509"

    def __init__(self, records=b"", ignored_pings=0):
        self.sent, self.queue, self.records, self.ignored = [], [], records, ignored_pings

    def write(self, r):
        self.sent.append(r)
        if r[1] == pf.PING:
            if self.ignored:
                self.ignored -= 1
                return
            self.queue += reports(bytes.fromhex("2c7b000020567d") + b"OK")
        elif r[1] == pf.CLOCK:
            self.queue += reports(bytes.fromhex("2e7b" + self.clock + "7d") + b"OK")
        elif r[1] == pf.READINGS:
            self.queue += reports((self.records or bytes.fromhex("2f7b7d")) + b"OK")

    def read(self, _timeout_s):
        return self.queue.pop(0) if self.queue else None

    def close(self):
        pass
