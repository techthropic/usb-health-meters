# SPDX-License-Identifier: MIT
from datetime import datetime
from types import SimpleNamespace

import pytest
from fakes import FakePF100, blow

from usb_health_meters import microlife_pf100 as pf
from usb_health_meters.common import Forbidden, ProtocolError

NOW = datetime(2026, 1, 5, 20, 0)


def test_whole_session():
    m = FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25) + blow(26, 1, 1, 7, 30, 360, 2.3) + blow(26, 1, 2, 8, 0, 410, 3.05))
    d = pf.run(m)
    assert d.complete and [(r["pef_l_min"], r["fev1_l"]) for r in d.readings] == [(350, 2.25), (360, 2.3), (410, 3.05)]
    assert d.readings[0] == {"device": "microlife-pf100", "measured_at": "2026-01-01T07:30:00+01:00",
                             "pef_l_min": 350, "fev1_l": 2.25}
    assert d.meter_clock == datetime(2026, 1, 5, 20, 15, 9)
    assert {r[1] for r in m.sent} == {pf.PING, pf.CLOCK, pf.READINGS}


def test_every_fev1_is_exactly_two_decimals():
    for n in range(1000):
        assert pf.decode_record(blow(26, 1, 1, 7, 30, 350, n / 100))[2] == n / 100


def test_empty_memory():
    d = pf.run(FakePF100())
    assert d.complete and d.readings == []


def test_info_only_downloads_nothing():
    m = FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25))
    assert pf.run(m, info_only=True).readings == [] and pf.READINGS not in {r[1] for r in m.sent}


@pytest.mark.parametrize("command", [0x2D, 0x3F, 0x4A, 0x00, 0xFF])
def test_nothing_else_can_be_sent(command):
    with pytest.raises(Forbidden):
        pf.frame(command)


def test_waits_until_it_is_switched_on(monkeypatch):
    monkeypatch.setattr(pf.Session.__init__, "__defaults__", (None, 0.01))
    assert pf.run(FakePF100(ignored_pings=2)).complete


def test_another_product_behind_the_same_usb_id():
    m = FakePF100()
    m.write = lambda r: m.queue.append(bytes.fromhex("064d30303030300a"))
    with pytest.raises(ProtocolError, match="is this a PF100"):
        pf.run(m)


def test_stale_buffer_is_ignored():
    assert pf.payload(bytes.fromhex("f32c7b0003000500")) == bytes.fromhex("2c7b00")


def test_untrusted_records_are_set_aside():
    d = pf.to_download(blow(26, 1, 1, 7, 30, 350, 2.25) + blow(10, 1, 1, 0, 0, 300, 2.0) + blow(99, 1, 1, 0, 0, 300, 2.0)
                       + bytes.fromhex("2f7b261399000000000000" "7d") + blow(26, 1, 2, 7, 30, 901, 2.3)
                       + blow(26, 1, 2, 7, 31, 900, 2.3), NOW)
    assert [r["pef_l_min"] for r in d.readings] == [350, 900]
    assert [q["order"] for q in d.quarantined] == [1, 2, 3, 4] and "Hi" in d.quarantined[3]["reason"]


def test_factory_date_is_set_aside_even_with_nothing_to_compare():
    d = pf.to_download(blow(0, 1, 1, 0, 0, 300, 2.0), NOW)
    assert not d.readings and "impossible" in d.quarantined[0]["reason"]


class Slow(FakePF100):
    """Every report takes time, on a simulated clock. After `cut` reports it goes silent."""

    def __init__(self, records, cut=None):
        super().__init__(records)
        self.now, self.cut, self.delivered = 0.0, cut, 0

    def read(self, timeout_s):
        if self.queue and self.delivered != self.cut:
            self.now += 0.014
            self.delivered += 1
            return self.queue.pop(0)
        self.now += timeout_s
        return None


FULL = b"".join(blow(26, 1, 1 + i // 24, i % 24, 30, 350, 2.25) for i in range(pf.CAPACITY))


def test_full_memory_takes_longer_than_the_timeout(monkeypatch):
    m = Slow(FULL)
    monkeypatch.setattr(pf, "time", SimpleNamespace(monotonic=lambda: m.now))
    s = pf.Session(m)
    assert len(s.ask(pf.READINGS)) == pf.CAPACITY * pf.RECORD and m.now > s.timeout_s


def test_going_silent_halfway_is_an_error(monkeypatch):
    m = Slow(FULL, cut=50)
    monkeypatch.setattr(pf, "time", SimpleNamespace(monotonic=lambda: m.now))
    with pytest.raises(TimeoutError):
        pf.Session(m).ask(pf.READINGS)


def test_warns_before_the_memory_rolls_over():
    late = datetime(2026, 2, 1)
    assert not pf.to_download(FULL[:pf.RECORD * (pf.CLEAR_FROM - 1)], late).warnings
    assert "almost full" in pf.to_download(FULL[:pf.RECORD * pf.CLEAR_FROM], late).warnings[0]


def test_a_future_date_stays_set_aside_when_its_day_comes():
    good, wrong = [blow(26, m, 1, 7, 30, 350, 2.25) for m in (1, 2, 3)], blow(26, 6, 1, 7, 30, 350, 2.25)
    data = good[0] + good[1] + wrong + good[2]
    march, july = datetime(2026, 3, 2), datetime(2026, 7, 1)
    first = pf.to_download(data, march)
    assert len(first.readings) == 3 and first.quarantined[0]["raw"] == wrong.hex()
    later = pf.to_download(data, july, distrusted=frozenset({wrong.hex()}))
    assert later.readings == first.readings and len(later.quarantined) == 1


def test_a_device_that_never_stops_is_dropped(monkeypatch):
    monkeypatch.setattr(pf, "DRAIN_S", 0.05)

    class Noisy:
        def read(self, _timeout_s):
            return b"\xf1\x00" + bytes(6)

        def write(self, _report):
            raise AssertionError("nothing should be sent")

    with pytest.raises(pf.ProtocolError, match="stop talking"):
        pf.Session(Noisy()).ask(pf.PING)
