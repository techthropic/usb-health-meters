# Adding another meter

You do not need to be an expert, but you need the meter, patience and care: it is a medical device and its memory may be
the only copy.

1. **Identify it.** `lsusb` for the ID, and the exact model from the label. Search for that ID before anything else:
   somebody may have done it.
2. **Save the readings first**, by hand from the screen if there is no other way.
3. **Watch, do not guess.** Record the official program talking to the meter (USBPcap on Windows, `usbmon` and Wireshark on
   Linux). Know beforehand whether that program erases the meter.
4. **Separate the harmless from the dangerous.** Whatever goes out *after* the download is suspicious: that is where the PF100
   erases. Anything you cannot explain does not go in.
5. **Write the allowlist before the driver**, with only what reads.
6. **Decode with the screen next to you.** A believable value is not a verified value.
7. **Look for the odd cases:** no readings, a full memory, out-of-range values, a clock that went back.

In the code, a meter is one module with a `Session` (bytes), a `to_download` (readings) and a `run`; an entry in `cli.py`
and another in `mqtt.py`; a fake meter in `tests/fakes.py`; two lines in the udev rule; and its protocol page here, saying
what was checked and what was not. [The PF100 driver](../src/usb_health_meters/microlife_pf100.py) is the short one to copy.

**Do not attach raw logs or captures to an issue**: they hold your readings and, often, the serial number.
