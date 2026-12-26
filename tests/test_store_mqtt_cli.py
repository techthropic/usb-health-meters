# SPDX-License-Identifier: MIT
import json
import stat

import pytest
from fakes import FakeActive, FakePF100, blow, entry

from usb_health_meters import accu_chek_active as ac
from usb_health_meters import cli, mqtt, store
from usb_health_meters import microlife_pf100 as pf

A = {"device": "microlife-pf100", "measured_at": "2026-01-01T07:30:00+01:00", "pef_l_min": 350, "fev1_l": 2.25}
B = {**A, "measured_at": "2026-01-02T07:30:00+01:00", "pef_l_min": 360}
CONFIG = {"MQTT_BASE": "usb-health-meters", "MQTT_DISCOVERY": "homeassistant"}


class FakeBroker:
    def __init__(self, fail_at=None):
        self.sent, self.fail_at = [], fail_at

    def publish(self, topic, payload, retain=False):
        if self.fail_at is not None and len(self.sent) == self.fail_at:
            raise mqtt.PublishError("down")
        self.sent.append((topic, json.loads(payload), retain))


def test_store_adds_only_what_is_new_and_never_removes():
    assert store.merge(pf.DEVICE, [A, B]) == 2
    assert store.merge(pf.DEVICE, [B]) == 0
    assert store.merge(pf.DEVICE, []) == 0
    assert store.load(pf.DEVICE) == [A, B]
    path = store.data_dir() / f"{pf.DEVICE}.jsonl"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_later_meal_mark_updates_the_reading():
    r = {"device": ac.DEVICE, "measured_at": "2026-01-01T07:30:00+01:00", "glucose_mg_dl": 100}
    store.merge(ac.DEVICE, [r])
    assert store.merge(ac.DEVICE, [{**r, "meal": "after_meal"}]) == 0
    assert store.load(ac.DEVICE)[0]["meal"] == "after_meal"


def test_travelling_does_not_duplicate_the_history():
    store.merge(pf.DEVICE, [A])
    assert store.merge(pf.DEVICE, [{**A, "measured_at": "2026-01-01T07:30:00-05:00"}]) == 0
    assert store.load(pf.DEVICE) == [A]


def test_latest_is_retained_and_never_goes_back():
    b = FakeBroker()
    assert mqtt.publish(b, pf.DEVICE, [A, B], True, CONFIG)
    assert b.sent[-2] == ("usb-health-meters/microlife-pf100/latest", B, True)
    topic, recent, retained = b.sent[-1]
    assert topic.endswith("/recent") and retained and [r["pef_l_min"] for r in recent["readings"]] == [350, 360]
    assert [x[2] for x in b.sent if x[0].endswith("/reading")] == [False, False]
    assert not mqtt.publish(FakeBroker(), pf.DEVICE, [A, B], True, CONFIG)
    back = FakeBroker()
    assert not mqtt.publish(back, pf.DEVICE, [A], True, CONFIG)
    assert not [x for x in back.sent if x[0].endswith("/latest")]


def test_latest_is_sent_again_to_the_same_or_another_broker():
    mqtt.publish(FakeBroker(), pf.DEVICE, [A], True, CONFIG)
    same = FakeBroker()
    assert not mqtt.publish(same, pf.DEVICE, [A], True, CONFIG) and same.sent[-2][0].endswith("/latest")
    other = FakeBroker()
    assert mqtt.publish(other, pf.DEVICE, [A], True, {**CONFIG, "MQTT_HOST": "new"})


def test_partial_download_does_not_move_latest():
    b = FakeBroker()
    assert not mqtt.publish(b, pf.DEVICE, [A], False, CONFIG)
    assert not [x for x in b.sent if x[0].endswith("/latest")]


def test_broker_down_at_the_end_retries_latest_next_time():
    n = len(mqtt.discovery(pf.DEVICE, "x", "y")) + 1
    with pytest.raises(mqtt.PublishError):
        mqtt.publish(FakeBroker(fail_at=n), pf.DEVICE, [A], True, CONFIG)
    assert mqtt.publish(FakeBroker(), pf.DEVICE, [A], True, CONFIG)


def test_no_statistics_and_a_bounded_attribute():
    for device in mqtt.SENSORS:
        assert not [m for m in mqtt.discovery(device, "x", "y").values() if "state_class" in m]
    b = FakeBroker()
    many = [{**A, "measured_at": f"2026-01-01T{i // 60:02d}:{i % 60:02d}:00+01:00"} for i in range(240)]
    mqtt.publish(b, pf.DEVICE, many, True, CONFIG)
    assert len([x for x in b.sent if x[0].endswith("/reading")]) == 240
    assert len(b.sent[-1][1]["readings"]) == mqtt.RECENT and len(json.dumps(b.sent[-1][1])) < 16000


def test_discovery_can_be_switched_off():
    b = FakeBroker()
    mqtt.publish(b, pf.DEVICE, [A], True, {**CONFIG, "MQTT_DISCOVERY": "off"})
    assert all(t.startswith("usb-health-meters/") for t, _, _ in b.sent)


def use(monkeypatch, driver, fake):
    monkeypatch.setattr(driver, "UsbTransport", lambda: fake)
    monkeypatch.setattr(cli, "notify", lambda *a: notes.append(a))
    notes: list = []
    return notes


def test_read_shows_and_saves(monkeypatch, capsys):
    use(monkeypatch, pf, FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25)))
    assert cli.main(["read", pf.DEVICE, "--format", "csv"]) == 0
    out = capsys.readouterr()
    assert out.out.splitlines() == ["measured_at,pef_l_min,fev1_l", "2026-01-01T07:30:00+01:00,350,2.25"]
    assert "1 new" in out.err and len(store.load(pf.DEVICE)) == 1


def test_auto_never_prints_health_values(monkeypatch, capsys):
    notes = use(monkeypatch, ac, FakeActive([entry(2026, 1, 1, 7, 30, 12, 137)]))
    assert cli.main(["auto", ac.DEVICE]) == 0
    out = capsys.readouterr()
    assert "137" not in out.out + out.err + str(notes) and "1 new" in out.out and "MQTT not configured" in out.out


def test_auto_keeps_the_readings_if_the_broker_is_down(monkeypatch):
    notes = use(monkeypatch, pf, FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25)))
    mqtt.config_path().parent.mkdir(parents=True)
    mqtt.config_path().write_text("MQTT_HOST=nowhere.invalid\n")
    monkeypatch.setattr(cli, "publish", lambda d: (_ for _ in ()).throw(mqtt.PublishError("down")))
    assert cli.main(["auto", pf.DEVICE]) == 1
    assert len(store.load(pf.DEVICE)) == 1 and "NOT sent" in notes[0][1] and notes[0][2]


def test_set_aside_readings_are_kept_on_disk(monkeypatch, capsys):
    for _ in range(2):
        use(monkeypatch, pf, FakePF100(blow(26, 1, 2, 7, 30, 350, 2.25) + blow(25, 1, 1, 7, 30, 360, 2.3)))
        assert cli.main(["read", pf.DEVICE]) == 0
    kept = store.set_aside_path(pf.DEVICE).read_text().splitlines()
    assert len(kept) == 1 and json.loads(kept[0])["raw"] == blow(25, 1, 1, 7, 30, 360, 2.3).hex()
    assert "set-aside.jsonl" in capsys.readouterr().err


def test_an_error_while_closing_does_not_lose_the_download(monkeypatch):
    fake = FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25))
    fake.close = lambda: (_ for _ in ()).throw(OSError("gone"))
    use(monkeypatch, pf, fake)
    assert cli.main(["auto", pf.DEVICE]) == 0 and len(store.load(pf.DEVICE)) == 1


def test_no_save_writes_nothing_and_raw_log_is_private(monkeypatch, tmp_path):
    use(monkeypatch, pf, FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25)))
    monkeypatch.setattr(mqtt, "load_config", lambda: CONFIG)
    broker = FakeBroker()
    broker.close = lambda: None
    monkeypatch.setattr(mqtt, "PahoBroker", lambda *a: broker)
    log = tmp_path / "raw.log"
    log.touch(mode=0o644)
    assert cli.main(["read", pf.DEVICE, "--no-save", "--mqtt", "--raw-log", str(log)]) == 0
    assert broker.sent and not store.data_dir().exists() and stat.S_IMODE(log.stat().st_mode) == 0o600


def test_config(tmp_path):
    f = tmp_path / "mqtt.env"
    f.write_text("# comment\nMQTT_HOST='broker'\nMQTT_PASS=a=b\n")
    c = mqtt.load_config(f)
    assert c["MQTT_HOST"] == "broker" and c["MQTT_PASS"] == "a=b" and c["MQTT_PORT"] == "1883"
    for bad in ("MQTT_PORT=1\n", "MQTT_HOST=x\nMQTT_PORT=abc\n"):
        f.write_text(bad)
        with pytest.raises(mqtt.PublishError):
            mqtt.load_config(f)


def test_unsent_readings_go_out_even_if_the_meter_was_cleared():
    store.merge(pf.DEVICE, [A])
    store.queue(pf.DEVICE, [A])
    with pytest.raises(mqtt.PublishError):
        mqtt.publish(FakeBroker(fail_at=0), pf.DEVICE, [A], True, CONFIG)
    store.merge(pf.DEVICE, [B])  # the meter was cleared, and has only B
    store.queue(pf.DEVICE, [B])
    b = FakeBroker()
    mqtt.publish(b, pf.DEVICE, [B], True, CONFIG)
    assert [x[1] for x in b.sent if x[0].endswith("/reading")] == [A, B] and not store.queued(pf.DEVICE)
    assert [r["pef_l_min"] for r in b.sent[-1][1]["readings"]] == [350, 360]  # the charts keep both


def test_a_reading_first_seen_in_the_future_is_remembered():
    store.keep_set_aside(pf.DEVICE, [{"reason": "date in the future: 2027-01-01", "raw": "aa"},
                                     {"reason": "older than the previous reading", "raw": "bb"}])
    assert store.distrusted(pf.DEVICE) == {"aa"}


def test_a_failure_while_saving_is_announced(monkeypatch, capsys):
    store.merge(pf.DEVICE, [A])
    (store.data_dir() / f"{pf.DEVICE}.jsonl").write_text('{"pef_l_min": 777')
    notes = use(monkeypatch, pf, FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25)))
    assert cli.main(["auto", pf.DEVICE]) == 1
    assert "NOT be saved" in notes[0][1] and "777" not in capsys.readouterr().err
    use(monkeypatch, pf, FakePF100(blow(26, 1, 1, 7, 30, 350, 2.25)))
    assert cli.main(["read", pf.DEVICE]) == 1
    out = capsys.readouterr()
    assert "350" in out.out and "NOT saved" in out.err
