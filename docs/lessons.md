# What we learned, and what did not work

English · [Español](lessons.es.md)

Everything here cost time. It is written for whoever repairs this, adds a meter, or fights with a similar one. The byte
formats are in the [Accu-Chek Active](accu-chek-active-protocol.md) and [PF100](microlife-pf100-protocol.md) pages.

## Accu-Chek Active

| What we tried | What happened |
|---|---|
| Sending the first message | The meter answers `E6 00 00 02 00 00` (abort) or nothing. **It starts the conversation**; the computer waits for `E2 00` |
| Commands of the older, infrared Accu-Chek (`01`, `0B`, `0D`, `C`…) | Silence and timeouts. This model speaks something else |
| Treating any answer as success | An early script celebrated the abort message. Check *what* came back |
| Offsets copied from the Accu-Chek Guide | Believable, wrong glucose: its records are 12 bytes and these are 10 |
| Going through the official program | It works: SmartPix (Windows) makes a PDF and the text can be extracted. It needs Windows and a person every time |
| Finding the asterisk mark | It is on the screen and not in any of the four segments sent over USB |

- **To learn what a code means, change one thing on the meter and download again.** That is how the meal marks came out:
  mark a reading, download, compare with the screen.
- After one session the meter may ignore the next one for a few seconds. It is not broken.
- It does not measure while the cable is connected (manual). Unplug it first.
- Changing the battery keeps the readings (manual), but the clock can come back in another year.

## Microlife PF100

| What we tried | What happened |
|---|---|
| Writing to `/dev/ttyUSB0` | Linux offers a serial port, but the meter does not speak that way. It is interrupt reports |
| Replaying bytes copied from a USBPcap capture | They included USBPcap's own header, which is not part of the message |
| Reading every byte of each report | The tail is left over from earlier messages. Only the count in the first byte is good |
| A 3-second limit for the download | Fine with a few readings; it failed from about 120. The limit has to be on *silence*, not on the total |

- **What the official program does**, seen in a capture: ping, ping, `4a`, download, clock, ping. About 7.5 seconds
  later, on its own, it writes the best value and **erases the meter**.
- **How that was found:** the official program in a Windows virtual machine, with USB traffic recorded. One short session
  was enough. If you do this, know that the capture holds your readings and that the program will empty the meter.
- One reading per switch-on, the best blow (manual). To keep three separate blows, switch it off and on between them.
  Even so, we have seen identical records in the same minute, and do not know why.
- **Clearing it by hand** (manual): hold both memory arrows for 5 seconds and let go; while `clr` blinks, about 3 seconds,
  **ON/OFF erases everything**. Both arrows again erase only the last reading.
- Without batteries it keeps the readings but not the time, and does not measure until the clock is set.
- It appears as a `ttyUSB` port. A tool that flashes microcontrollers could pick it: unplug it first.

## Clocks lie

The worst failure is not an error, it is a wrong date that looks right. A meter that lost power stamps today's reading
with a date from years ago.

- Memory goes from oldest to newest, so a date earlier than the previous one is impossible. That reading is set aside.
- A date in the future is set aside too, and **stays** set aside when that day comes: it is still wrong, and it would push
  out every good reading after it.
- Fixing the clock later does **not** fix the readings already taken.
- With an empty memory there is nothing to compare with, and no program can tell.
- The meter does not know about time zones. If the zone is part of what identifies a reading, travelling duplicates your
  whole history.

## Numbers that are not numbers

- **Hi and Lo are not values.** Some programs store 601 and 9 for them, and an average or an alarm then uses them. Here
  they travel as `null` plus a flag.
- `3 + 28/100` is `3.2800000000000002` on a computer. Build it as `328/100`, or the same reading may look like two.

## MQTT and Home Assistant

- **A reading is sent when the broker confirms it**, not when the program says so. Brokers restart.
- The whole memory goes out on every connection. It looks wasteful, and it is what makes everything recover by itself.
- An automation with `mode: queued` stops at 10 by default. Two hundred readings arrive at once and **the rest vanish
  without an error**. Set `max`.
- Do not pass numbers through a template: `100` can arrive as `"100"` or `100.0`, and a strict program rejects it.
- **No `state_class`**: long-term statistics would file last week's reading under today.
- The normal history graph does the same. For real dates, use the `recent` topic: see
  [the dashboard](home-assistant.md).
- In dashboard templates, a missing field needs `| default('')`: without it the whole card came out empty, with nothing in the log.
- Mosquitto writes retained messages to disk every so often. A power cut right after a reading can lose `latest`; that is
  why it is sent again on every connection.

## What we do not know

- How **Hi** travels on the PF100, and whether a real **Hi** or **Lo** from the Accu-Chek matches what others documented.
- What a control-solution test looks like on the Accu-Chek Active.
- How the PF100 sends a memory that has already gone around (more than 240 readings).
- What `4a` and the ping's `00 20 56` mean on the PF100.
- Whether a meter set to mmol/L still sends mg/dL.

If you have the answer to one of these, [tell us](https://github.com/techthropic/usb-health-meters/issues).
