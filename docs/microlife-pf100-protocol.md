# Microlife PF100 USB protocol (04b4:5500)

How the **Microlife PF100** peak flow and FEV1 meter talks over USB, checked against one real meter and a capture of the
official software. We found no published specification. The driver is
[`microlife_pf100.py`](../src/usb_health_meters/microlife_pf100.py). If this page and the meter disagree, the meter is
right: please report it.

## ⚠ Two commands destroy data

| Command | Effect |
|---|---|
| **`2d`** | **erases the whole memory**, with no confirmation |
| **`3f`** | **writes** a 16-bit value: the official software uses it for the best PEF |

They look exactly like the harmless ones. The official software sends both by itself after each download. This project
never sends them; we know them only from the capture.

## Transport

- USB `04b4:5500`, a generic Cypress bridge that calls itself «HID->COM RS232». **Other products use the same ID**,
  including some blood pressure monitors: check that the answers look like a PF100.
- Interrupt IN `0x81`, interrupt OUT `0x02`, 8-byte reports.
- Linux binds it to `cypress_m8` as `/dev/ttyUSB*`. **That serial port does not speak this protocol**: detach the driver and
  use the interrupt endpoints.
- The meter must be switched on. Until then it does not answer.

## Messages

First byte of every report: high nibble, direction (`0` request, `F` answer); low nibble, how many of the next bytes
count. **The rest is stale buffer**, and it can look like data.

A message spans several reports:

```
request:  <cmd> 7B 7D                  '{' '}'
answer:   <cmd> 7B [data] 7D 4F 4B     '{' … '}' 'O' 'K'
```

There is no visible checksum.

| Command | Answer | Checked on a meter |
|---|---|---|
| `2c` | ping: `00 20 56`, meaning unknown | yes |
| `2e` | clock: `YY MM DD hh mm ss`, BCD | yes |
| `2f` | every stored reading | yes, repeated downloads are identical |
| `4a` | `06 03`, meaning unknown | only in the capture |

Another user's meter [answers the ping with a different byte](https://github.com/sarahemm/pf100/pull/1), so there may
be more than one revision.

## Reading: 12 bytes, repeated

| Byte | Content |
|---|---|
| 0-1 | `2F 7B` |
| 2-6 | year (20YY), month, day, hour, minute, BCD |
| 7-8 | PEF in L/min, BCD, **low byte first** (`50 03` = 350) |
| 9-10 | FEV1 in litres × 100, BCD, low byte first (`25 02` = 2.25) |
| 11 | `7D` |

An empty memory answers `2F 7B 7D`.

- **Minutes, not seconds.** Two readings can share a date.
- According to the manual, the meter keeps one reading per switch-on, the best blow, and 240 in total. When full it drops the oldest. We have
  not seen how a rolled-over memory looks over USB.
- How a **Hi** (over 900 L/min) travels is unknown: the driver sets anything above 900 aside.
- About 500 bytes/s: a full memory takes around 6 seconds. Use a silence timeout, not a total one.

## Clock

Without batteries it stops, and the meter does not measure until you set it by hand. We know of no USB command that sets
it, and did not guess.

## Sources

[sarahemm/pf100](https://github.com/sarahemm/pf100) (Ruby, MIT), which worked it out first, and
[wpride/py-usb-peakflow](https://github.com/wpride/py-usb-peakflow).
