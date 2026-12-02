"""Date-only booking and blocked-range models using ``[start, end)``.

Dates are stored as ``YYYY-MM-DD`` strings and never routed through UTC
timestamps, so a calendar day cannot shift across timezones.
"""

import re
from datetime import date, datetime, timedelta
from typing import Annotated

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

_DATE_ONLY_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date_only(value: object) -> date:
    """Accept only a date object or a strict ``YYYY-MM-DD`` string.

    Datetimes, timestamps and non-ISO strings are rejected on purpose: passing
    them through would invite timezone conversions that change the calendar
    date.
    """
    if isinstance(value, datetime):
        raise ValueError(
            "must be a date-only value in YYYY-MM-DD format, not a datetime"
        )
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not _DATE_ONLY_PATTERN.fullmatch(text):
            raise ValueError("must be a date-only value in YYYY-MM-DD format")
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(
                "must be a valid calendar date in YYYY-MM-DD format"
            ) from exc
    raise ValueError("must be a date-only value in YYYY-MM-DD format")


DateOnly = Annotated[date, BeforeValidator(_date_only)]


def nights_between(start: date, end: date) -> int:
    """Calendar days in the half-open interval ``[start, end)``.

    For a booking this is the number of occupied nights. It is negative when
    ``end`` is earlier than ``start``; the models below reject that case.
    """
    return (end - start).days


def occupied_nights(start: date, end: date) -> tuple[date, ...]:
    """Every night occupied by ``[start, end)``, excluding the end date."""
    night_count = nights_between(start, end)
    return tuple(start + timedelta(days=offset) for offset in range(night_count))


class BookingDates(BaseModel):
    """Validated booking dates for the half-open interval ``[check_in, check_out)``.

    ``total_nights`` may be supplied by a client, but it is only accepted when
    it matches the calendar-day difference. The field is always populated with
    the derived value so stored records and responses cannot disagree.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    check_in: DateOnly
    check_out: DateOnly
    total_nights: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _validate_stay(self):
        expected = nights_between(self.check_in, self.check_out)
        if expected < 1:
            raise ValueError(
                "check_out must be later than check_in; "
                "zero-night bookings are not allowed"
            )
        if self.total_nights is not None and self.total_nights != expected:
            raise ValueError(
                "total_nights must equal the calendar-day difference between "
                f"check_out and check_in ({expected})"
            )
        self.total_nights = expected
        return self

    def to_document(self) -> dict:
        """MongoDB-ready fields with date-only ``YYYY-MM-DD`` strings."""
        return {
            "check_in": self.check_in.isoformat(),
            "check_out": self.check_out.isoformat(),
            "total_nights": self.total_nights,
        }


class BookingCreate(BookingDates):
    """Date-only booking request.

    The full booking document in :mod:`app.bookings` builds on this model, so
    both share exactly the same stay validation and storage format.
    """


class BlockedDateRange(BaseModel):
    """Validated manual availability block using ``[start_date, end_date)``.

    For example, 2026-11-03 to 2026-11-05 blocks 2026-11-03 and 2026-11-04.
    The guest may check in on 2026-11-05 when nothing else blocks it.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    start_date: DateOnly
    end_date: DateOnly

    @model_validator(mode="after")
    def _validate_block(self):
        if nights_between(self.start_date, self.end_date) < 1:
            raise ValueError(
                "end_date must be later than start_date; "
                "an empty blocked range is not allowed"
            )
        return self

    def to_document(self) -> dict:
        """MongoDB-ready fields with date-only ``YYYY-MM-DD`` strings."""
        return {
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
        }


class BlockedDateCreate(BlockedDateRange):
    """Date-only blocked range request.

    The full blocked-date document in :mod:`app.blocked_dates` builds on this
    model, so both share exactly the same range validation and storage format.
    """
