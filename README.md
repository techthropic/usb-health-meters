# usb-health-meters

English · **[Español](README.es.md)**

**Read your USB glucose meter or peak flow meter on Linux without the manufacturer's software.** Plug it in, and the
readings are saved on your computer and show up in Home Assistant. It only reads: it never erases or changes anything
on the meter.

![Demo: two commands read the simulated meters, and the readings appear in Home Assistant. Made-up values.](docs/demo.gif)

## Is this what you are looking for?

- You have an **Accu-Chek Active** with a USB port and want your readings **on Linux, as CSV or JSON, or in Home
  Assistant**, without SmartPix, the manufacturer's Windows program.
- You have a **Microlife PF100** (peak flow and FEV1) and want to download it **without Asthma Analyzer+**, which is
  only for Windows and Mac and **erases the meter after downloading**.
- You want to know how either of them talks over USB: the protocols are written down, for
  [Accu-Chek Active](docs/accu-chek-active-protocol.md) and [PF100](docs/microlife-pf100-protocol.md).

It is not for the Accu-Chek **Guide** (try [emogenet/accuchek](https://github.com/emogenet/accuchek)), for Bluetooth
meters or for continuous glucose sensors.

> **Not a medical device.** Do not decide on treatment with what you see here: check the meter's screen and talk to your
> doctor.

## Tested with

| Meter | USB ID | Status |
|---|---|---|
| Accu-Chek Active, model GB, mg/dL | `173a:21cc` | ✅ one meter, readings compared with its screen |
| Microlife PF100 | `04b4:5500` | ✅ one meter; readings not yet compared one by one with its screen |
| Accu-Chek Active set to mmol/L | `173a:21cc` | ❓ not tested |
| Microlife PF200 | unknown | ❓ uses the same official software, nothing else is known |
| Accu-Chek Guide | `173a:21d5` | ❌ different records: it is refused, so it cannot show wrong values |

**Status: beta.** Tested with one unit of each meter. Over 24 recorded sessions, this version gives the same readings and sends
the same bytes as the earlier code it comes from; with both meters connected, it also gave the same readings. Starting by
itself when a meter is plugged in has not been tried yet with this version. The recordings hold real health data, so they are not here.

**Tried it with another one? [Tell us](https://github.com/techthropic/usb-health-meters/issues/new?template=device-report.yml)**, whether it worked or not.

## What you get

![A reading goes from the meter, over USB, to your Linux computer, and from there to a file, Home Assistant or your own program. Erase, write and set-clock commands are never sent.](docs/how-it-works-en.png)

- **Automatic**: plug the meter in and that is all. A notification says when it is done.
- **Your file**: every reading, kept even if you clear the meter. Two identical ones in the same minute count
  as one. Impossible dates go to a separate file.
- **Meal marks** of the Accu-Chek Active: before and after eating.
- **[A Home Assistant dashboard](docs/home-assistant.md)** ready to paste, and charts with the real date of each measurement.
- **[Forwarding](docs/home-assistant.md#4-send-them-to-another-program)** to another program, without losing readings.
- **A simulator**, to try all of it without a meter: `python3 tools/simulate.py accu-chek-active`.
- **[What we learned and what did not work](docs/lessons.md)**, the two protocols, and
  [how to add another meter](docs/adding-a-meter.md).

[![Dashboard with glucose and breathing. Made-up values.](docs/dashboard-en.png)](docs/home-assistant.md)
[![Charts of glucose and peak flow. Made-up values.](docs/charts.png)](docs/home-assistant.md#3-charts-with-real-dates)

## Install

Debian or Ubuntu, Python 3.10 or later:

```bash
sudo apt install git pipx libusb-1.0-0 libnotify-bin
git clone https://github.com/techthropic/usb-health-meters
cd usb-health-meters
pipx install .
pipx ensurepath        # then open a new terminal, in this same folder
system/install.sh      # permission to use the meter, and automatic reading
```

`system/install.sh --show` prints what it would install without changing anything; `--remove` uninstalls it, and
`pipx uninstall usb-health-meters` removes the program. Your readings stay.

## Use

**Plug the meter in.** (Switch the PF100 on as well.) A desktop notification says when you can unplug it.

By hand:

```bash
usb-health-meters info accu-chek-active                   # model and clock, no readings
usb-health-meters read accu-chek-active                   # show and save
usb-health-meters read microlife-pf100 --format csv > peakflow.csv
```

Your readings are kept in `~/.local/share/usb-health-meters/`, one file per meter, and are never deleted from there,
even if you clear the meter.

**Home Assistant:** put your MQTT broker (the program that passes messages to Home Assistant) in `~/.config/usb-health-meters/mqtt.env` and the sensors appear by themselves:
[step by step](docs/home-assistant.md).

**Ours: Bitácora Health**, an open platform for your health data that runs on your own server, without third-party
services. It brings these meters together with a watch, a smart scale, your workouts and your goals. It is under
construction and will be online soon.

## What can go wrong

- **The meter's clock.** Without batteries it stops or goes back years, and new readings get a wrong date. The program
  warns you when the clock is off, and moves readings with an impossible or out-of-order date to a separate file,
  `<meter>.set-aside.jsonl`. **It cannot catch every case**: with an empty memory, a wrong date looks as good as any.
- **The PF100 shares its USB ID with other products**, including some blood pressure monitors. If one is plugged in, the
  program asks it to identify itself, for up to a minute, and stops if the answer is not a PF100's. If you own one, delete the two
  PF100 lines from `/etc/udev/rules.d/70-usb-health-meters.rules`.
- **While connected, the PF100 takes a `/dev/ttyUSB*` port.** Unplug it before flashing a microcontroller.
- **Before clearing a meter by hand**, check that its readings are in your file.
- **It does not set the meter's clock**, on purpose. Do it on the meter.
- `Hi` and `Lo` readings, and control-solution tests, are handled as documented by others: we have not seen a real one.

## Who made this

> A drop of your blood becomes a number. From then on, the number answers to somebody else's program.

What power does someone have when your health depends on a machine only they understand? That's one of the questions behind
**Techthropic**, a documentary channel, in Spanish, about how technology changes culture, power, the economy and daily
life. The first films are on the way:
**[subscribe on YouTube to catch the first one](https://www.youtube.com/@Techthropic)**.

Also on [Instagram](https://www.instagram.com/techthropic) · [TikTok](https://www.tiktok.com/@techthropic) ·
[X](https://x.com/techthropic).

## License and credits

[MIT](LICENSE). It stands on the work of [other people](CREDITS.md). Not related to Roche or Microlife. Made with the
help of an AI assistant (Claude). It is a personal project: reports are welcome, with no promised response time.
