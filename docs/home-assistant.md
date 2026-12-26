# Home Assistant and MQTT

English · [Español](home-assistant.es.md)

![Dashboard with the latest glucose, the latest peak flow and two tables with the real date of each reading. Made-up values.](dashboard-en.png)

Tested with Home Assistant 2026.11.3 and simulated meters.

## 1. Connect it

You need a **broker**, the program that passes the messages along, and the MQTT integration in Home Assistant:
[its guide](https://www.home-assistant.io/integrations/mqtt/) sets up both.

```bash
mkdir -p ~/.config/usb-health-meters
cp system/mqtt.env.example ~/.config/usb-health-meters/mqtt.env
chmod 600 ~/.config/usb-health-meters/mqtt.env
nano ~/.config/usb-health-meters/mqtt.env      # your broker, user and password
usb-health-meters read accu-chek-active --mqtt
```

A device appears by itself with these sensors:

| Meter | Sensors |
|---|---|
| Accu-Chek Active | Glucose (mg/dL, with `meal` and `flag` as attributes), Measured at, Recent readings |
| Microlife PF100 | Peak flow (L/min), FEV1 (L), Measured at, Recent readings |

## 2. The dashboard

Copy [`home-assistant/dashboard.yaml`](../home-assistant/dashboard.yaml)
([in Spanish](../home-assistant/dashboard.es.yaml)). It only uses cards that come with Home Assistant, and says **HI** or
**LO** when the meter did, instead of *unknown*.

## 3. Charts with real dates

![Two charts: glucose before and after meals, and peak flow, over thirty days. Made-up values.](charts.png)

**Home Assistant's own history places every reading at the moment you plugged the meter in**, not when you measured. The
"Recent readings" sensor carries the last 30 in your file with their real date, even if you cleared the meter.
[`home-assistant/charts.yaml`](../home-assistant/charts.yaml) draws them. It needs
[ApexCharts Card](https://github.com/RomRider/apexcharts-card), from HACS. The file is a list of two cards: paste it in the
raw configuration editor, under the `cards:` of a section, or take one card at a time without its first dash.

## 4. Send them to another program

[`home-assistant/forward-readings.yaml`](../home-assistant/forward-readings.yaml) sends each reading to a web address:
your diary, a database. Tested with 200 readings at once, and all 200 arrived.

## 5. Try it without a meter

```bash
pip install pyusb paho-mqtt      # inside a virtual environment
python3 tools/simulate.py accu-chek-active --mqtt --host YOUR-TEST-BROKER
python3 tools/simulate.py accu-chek-active --clean --host YOUR-TEST-BROKER
```

Add `--user NAME` if the broker asks for one. Use a test broker: on your real one, an invented reading would replace your latest.

## Topics

| Topic | Content |
|---|---|
| `usb-health-meters/<device>/reading` | one message per stored reading, QoS 1, not retained |
| `usb-health-meters/<device>/latest` | only the newest one, QoS 1, retained |
| `usb-health-meters/<device>/recent` | `{"readings": […]}`, the last 30, QoS 1, retained |

```json
{"device": "accu-chek-active", "measured_at": "2026-01-01T07:30:12+01:00", "glucose_mg_dl": 100, "meal": "before_meal"}
{"device": "microlife-pf100", "measured_at": "2026-01-01T07:30:00+01:00", "pef_l_min": 350, "fev1_l": 2.25}
```

- `measured_at` is when it was **measured**. The meter has no time zone, so it gets this computer's.
- **The whole memory is sent on every connection**, plus whatever could not be sent before. Whoever stores it must discard repeats by device, local time and values.
- `meal`: `before_meal` or `after_meal`, only if you marked the reading on the meter.
- `flag`: `high` or `low` when the screen said Hi or Lo. Then `glucose_mg_dl` is `null`: there is no number to show.
- `latest` never goes back, and does not move after an incomplete download.

## It is health data

`latest` and `recent` stay in the broker, and anyone who can log in to it can read them. There is no TLS support yet: use
it inside your own network, with a user and password.
