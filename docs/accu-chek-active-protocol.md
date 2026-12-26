# Accu-Chek Active USB protocol (173a:21cc)

How the **Accu-Chek Active, model GB** (the one with a micro-USB port) talks over USB, checked against one real
meter: `MODEL` `2102`, firmware `V02.04`, set to mg/dL. The driver is
[`accu_chek_active.py`](../src/usb_health_meters/accu_chek_active.py). If this page and the meter disagree, the meter
is right: please report it.

Marks: **[checked]** seen on our meter; **[reported]** taken from other projects or the standard, not seen by us.

## Transport

- USB Personal Healthcare Device Class (class 15), full speed, no kernel driver on Linux. **[checked]**
- Bulk OUT `0x01`, bulk IN `0x82`, 64-byte packets. **[checked]**
- The application protocol is ISO/IEEE 11073-20601, with the glucose specialization 11073-10417.
- Messages (APDUs) are longer than a packet: **reassemble them** using the length in bytes 2-3. **[checked]**
- Zero-length packets arrive and do not mean the session is over. **[reported]**
- The meter turns itself off a few minutes after being connected. **[reported]**
- Right after a session it may not start the next one. Wait a few seconds and try again. **[checked]**

## Session: the meter speaks first

This is the mistake that costs the most time. If the computer sends an association request, or the infrared commands of
older Accu-Chek meters, the meter answers `E6 00 00 02 00 00` (abort) or nothing at all. **[checked]**

```
meter → E2 00   association request, repeated about once a second
PC    → E3 00   association response
meter → E7 00   event 0D1C: configuration (object list, includes the PM-Store handle)
PC    → E7 00   acknowledgement, with config-report-id 0x4000
PC    → E7 00   GET: model, firmware, serial number, clock
PC    → E7 00   action 0C0D: list of segments
PC    → E7 00   action 0C1C: transfer a segment
meter → E7 00   event 0D21: data, one or more   (PC acknowledges each one)
PC    → E4 00   release        meter → E5 00
```

- Every `E7 00` message carries an invoke-id at offset 6. If it is wrong the meter drops the session without saying so. **[reported]**
- Our meter announces configuration `0x4040` and accepts the acknowledgement with `0x4000`. **[checked]**

## Segments

Identify them by label, not by number.

| Number | Label | Content |
|---|---|---|
| 0 | `PMSegGluc` | blood glucose **[checked]** |
| 1 | `PMSegCtrl` | control-solution tests **[reported]**, ours was empty |
| 2 | `PMSegError` | errors **[reported]**, ours was empty |
| 3 | `PMSegCMeal` | meal marks **[checked]** |

Attribute `0x097B` says how many entries each one has. Compare it with what arrives.

In each data message: instance at offset 22 (2 bytes), index at 24 (4), count at 28 (4), status at 32 (`0x80` first,
`0x40` last), size at 34 (2), entries from **36**. The acknowledgement repeats the 10 bytes from offset 22, followed by
`00 80`, and uses **the meter's** invoke-id. **[checked]**

## Glucose record: 10 bytes **[checked]**

| Offset | Content |
|---|---|
| 0-1 | year, BCD (`20 26`) |
| 2-6 | month, day, hour, minute, second, BCD |
| 7 | `00` |
| 8-9 | glucose in mg/dL, big-endian |

> **The Accu-Chek Guide (`173a:21d5`) uses 12-byte records.** Offsets copied from Guide clients give believable, wrong
> glucose values here. Work out the width as `size / count`, and refuse what you do not know.

The value is an SFLOAT. `07FE` (+infinity) is the screen's **Hi**, `0802` (−infinity) is **Lo** **[reported]**. `07FF`,
`0800` and `0801` are not measurements either.

## Meal marks **[checked]**

Each mark is its own 10-byte record in `PMSegCMeal`: the same date and time, to the second, as its glucose reading, and
a code where the glucose value would be.

| Icon on the screen | Code in `PMSegCMeal` |
|---|---|
| Whole apple (before a meal) | `724C` |
| Bell (before a meal, with a reminder) | `724C`: **the same**, so it cannot be told apart |
| Bitten apple (after a meal) | `7250` |
| Asterisk (other) | **nothing**: the meter shows it on its screen and does not export it |

`724C` and `7250` match the IEEE 11073 terms for *preprandial* and *postprandial*. We checked a handful of marked
readings on one meter, not every firmware.

## What this project never sends

| Message | Effect |
|---|---|
| Action `0C17` | sets the clock. It works on this meter (tried once), but a wrong time ruins the order of the readings |
| Action `0C0C` | clears segments, in the standard. Never tried |
| `E6 00` | aborts the session |

## Clock

The meter has no notion of time zones. When it loses power the clock can go back **years** and keep running, so new readings get an old
date that looks valid. **[checked]** Memory goes from oldest to newest: a reading dated before the previous one gives
it away.

## Sources

[Tidepool uploader](https://github.com/tidepool-org/uploader/tree/master/lib/drivers/roche) and
[emogenet/accuchek](https://github.com/emogenet/accuchek) (Accu-Chek Guide);
[accu-chek-active-linux](https://github.com/henriquegouveia85/accu-chek-active-linux) (same meter);
[librenard](https://librenard.fr/wiki/books/apprendre-a-parler-a-un-glucometre/page/la-conversation-pas-a-pas), a
byte-by-byte walkthrough, in French.
