# SPDX-License-Identifier: MIT
from datetime import datetime

import pytest
from fakes import FakeActive, entry

from usb_health_meters import accu_chek_active as ac
from usb_health_meters.common import Forbidden, ProtocolError

NOW = datetime(2026, 1, 5, 20, 0)
GLUCOSE = [entry(2026, 1, 1, 7, 30, 12, 88), entry(2026, 1, 1, 7, 30, 12, 88),
           entry(2026, 1, 2, 8, 0, 0, ac.SFLOAT_PLUS_INF), entry(2026, 1, 3, 8, 0, 0, ac.SFLOAT_MINUS_INF),
           entry(2026, 1, 4, 8, 0, 0, 135)]


def convert(glucose, meals=()):
    s = ac.Session(FakeActive(glucose, meals))
    s.segments = [ac.Segment(0, "PMSegGluc", records=[ac.decode_record(i, e) for i, e in enumerate(glucose)]),
                  ac.Segment(3, "PMSegCMeal", records=[ac.decode_record(i, e) for i, e in enumerate(meals)])]
    return ac.to_download(s, NOW)


def test_whole_session():
    m = FakeActive(GLUCOSE, [entry(2026, 1, 4, 8, 0, 0, 0x7250)])
    d = ac.run(m)
    assert d.complete and d.stored == 5 and not d.quarantined and not d.warnings
    assert [r["glucose_mg_dl"] for r in d.readings] == [88, 88, None, None, 135]
    assert [r.get("flag") for r in d.readings] == [None, None, "high", "low", None]
    assert d.readings[4]["meal"] == "after_meal" and "meal" not in d.readings[0]
    assert d.readings[0]["measured_at"] == "2026-01-01T07:30:12+01:00"
    assert d.details == {"model": "Roche 2102", "firmware": "V02.04"}  # and no serial number
    assert d.meter_clock == datetime(2026, 1, 5, 19, 0)
    assert len(m.acks) == 4 and m.sent[-1] == ac.RELEASE


def test_exact_outgoing_bytes():
    m = FakeActive(GLUCOSE)
    ac.run(m)
    assert m.sent[0].hex() == "e300002c0003507900268000000280008000000000000000800000000008123456780000000000000000000000000000"
    assert m.sent[1].hex() == "e700001600140002" "0201000e" "0000" "00000000" "0d1c" "0004" "4000" "0000"
    assert m.acks[0][22:34].hex() == "000000000000000000020080"


def test_info_only_downloads_nothing():
    m = FakeActive(GLUCOSE)
    d = ac.run(m, info_only=True)
    assert d.details["model"] == "Roche 2102" and not d.readings
    assert not [x for x in m.sent if ac.u16(x, 0) == ac.DATA and ac.u16(x, 8) == ac.ACTION]


@pytest.mark.parametrize("apdu", [
    "e60000020000",                                          # abort
    "e7000014001200120107000c01000c17000600010002000000",    # set the clock
    "e7000014001200120107000c01000c0c000600010002000000",    # clear segments
    "01", "0d", "e200",
])
def test_nothing_else_can_be_sent(apdu):
    with pytest.raises(Forbidden):
        ac.check_outgoing(bytes.fromhex(apdu))


def test_abort_keeps_what_arrived():
    d = ac.run(FakeActive(GLUCOSE, abort=True))
    assert len(d.readings) == 1 and not d.complete and d.warnings


def test_unplugged_halfway_keeps_what_arrived():
    m = FakeActive(GLUCOSE)
    answer = m.write

    def write(d):
        if len(m.acks) == 1:
            raise OSError("no such device")
        answer(d)

    m.write = write
    d = ac.run(m)
    assert d.readings and not d.complete


def test_missing_records_are_noticed():
    assert not ac.run(FakeActive(GLUCOSE[:2], declared=9)).complete


def test_empty_memory():
    d = ac.run(FakeActive([]))
    assert d.readings == [] and d.stored == 0 and d.complete and not d.warnings


def test_silent_meter_is_an_error(monkeypatch):
    m = FakeActive([])
    m.queue.clear()
    monkeypatch.setattr(ac.Session.__init__, "__defaults__", (None, 0.01))
    with pytest.raises(TimeoutError):
        ac.run(m)


def test_untrusted_dates_and_values_are_set_aside():
    d = convert([entry(2026, 1, 1, 7, 30, 12, 88), entry(2099, 1, 1, 0, 0, 0, 100), entry(2005, 1, 1, 0, 0, 0, 100),
                 bytes.fromhex("20261399000000000064"), entry(2026, 1, 3, 8, 0, 0, 0x2064),
                 entry(2025, 5, 5, 0, 0, 0, 100),  # the clock was reset: a date that looks fine and is not
                 entry(2026, 1, 4, 8, 0, 0, 90)])
    assert [r["glucose_mg_dl"] for r in d.readings] == [88, 90]
    assert [q["order"] for q in d.quarantined] == [1, 2, 3, 4, 5]


@pytest.mark.parametrize("raw", [0x07FF, 0x0800, 0x0801, 0x2064])
def test_special_values_are_not_measurements(raw):
    value, flag, problem = ac.decode_value(raw)
    assert value is None and flag is None and problem


def test_meal_marks():
    glucose = [entry(2026, 1, 1, h, 0, 0, 100) for h in (7, 9, 12, 18)]
    marks = [entry(2026, 1, 1, 7, 0, 0, 0x724C), entry(2026, 1, 1, 9, 0, 0, 0x7250),
             entry(2026, 1, 1, 12, 0, 0, 0x1234), entry(2026, 1, 1, 15, 0, 0, 0x7250)]
    d = convert(glucose, marks)
    assert [r.get("meal") for r in d.readings] == ["before_meal", "after_meal", None, None]
    assert d.warnings == ["2 meal marks not recognised"]


def test_guide_records_are_refused():
    """The Accu-Chek Guide uses 12-byte records: reading them as 10 gives believable, wrong values."""
    with pytest.raises(ProtocolError, match="not an Accu-Chek Active"):
        s = ac.Session(FakeActive([e + b"\0\0" for e in GLUCOSE]))
        s.associate(), s.read_identity(), s.read_segments()
        s.transfer(s.segments[0])


@pytest.mark.parametrize("raw", [0, 0x800, 0x803, 0xFFF, 0x1064])
def test_values_that_are_not_a_glucose(raw):
    assert ac.decode_value(raw)[0] is None and ac.decode_value(raw)[2]


def test_a_future_date_stays_set_aside_when_its_day_comes():
    wrong = entry(2026, 1, 3, 8, 0, 0, 100)
    s = ac.Session(FakeActive([]))
    s.segments = [ac.Segment(0, "PMSegGluc", records=[
        ac.decode_record(i, e) for i, e in enumerate([entry(2026, 1, 1, 8, 0, 0, 90), wrong, entry(2026, 1, 2, 8, 0, 0, 95)])])]
    d = ac.to_download(s, NOW, distrusted=frozenset({wrong.hex()}))
    assert [r["glucose_mg_dl"] for r in d.readings] == [90, 95]


def test_a_message_cut_short_keeps_what_arrived():
    m = FakeActive(GLUCOSE)
    real, cut = m._answer, []

    def answer(d, invoke, choice):
        if choice == ac.EVENT_ACK and ac.u16(d, 18) == ac.NOTI_SEGMENT and not cut:
            cut.append(1)
            m.queue.clear()
            m._push(bytes.fromhex("e70000020000"))
        else:
            real(d, invoke, choice)

    m._answer = answer
    d = ac.run(m)
    assert cut and d.readings and any("cut short" in w for w in d.warnings)
