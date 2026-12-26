# SPDX-License-Identifier: MIT
"""What every driver shares: errors, BCD, clock checks and the result of a download."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


class Forbidden(RuntimeError):
    """The driver tried to send something outside its allowlist. This must never happen."""


class ProtocolError(RuntimeError):
    pass


class Aborted(ProtocolError):
    """The meter ended the session."""


def bcd(byte: int) -> int:
    high, low = byte >> 4, byte & 0x0F
    if high > 9 or low > 9:
        raise ValueError(f"invalid BCD: {byte:02x}")
    return high * 10 + low


FUTURE = "date in the future"


@dataclass
class Download:
    """Result of one session, whatever the meter.

    `readings` are ready to publish, oldest first, in the meter's own order. `quarantined` holds
    records that were received but cannot be trusted (impossible date, value out of range).
    """

    device: str
    capacity: int
    stored: int = 0
    readings: list[dict] = field(default_factory=list)
    quarantined: list[dict] = field(default_factory=list)
    complete: bool = False
    meter_clock: datetime | None = None  # local time, no zone: meters do not know about zones
    pc_clock: datetime | None = None
    details: dict[str, str] = field(default_factory=dict)  # model, firmware… never the serial number
    warnings: list[str] = field(default_factory=list)

    @property
    def clock_offset(self) -> timedelta | None:
        if self.meter_clock is None or self.pc_clock is None:
            return None
        return self.meter_clock - self.pc_clock.replace(tzinfo=None)


def check_date(measured: datetime | None, previous: datetime | None, now: datetime) -> str | None:
    """Why a date cannot be trusted, or None. All local times without a zone.

    Meters lose their clock when the battery runs out, and then stamp new readings with old dates
    that look perfectly valid. Memory goes from oldest to newest, so a reading dated before the
    previous one gives it away. It cannot be noticed when there is no previous reading to compare.
    """
    if measured is None:
        return "invalid date"
    if measured.year < 2010:  # factory date after losing power
        return f"impossible date: {measured.isoformat()}"
    if measured > now + timedelta(days=1):
        return f"{FUTURE}: {measured.isoformat()}"
    if previous and measured < previous:
        return f"older than the previous reading: {measured.isoformat()}"
    return None


def with_zone(local: datetime) -> str:
    """ISO 8601 with this computer's UTC offset on that date."""
    return local.astimezone().isoformat()
