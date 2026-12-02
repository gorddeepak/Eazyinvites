"""Listing availability service and public availability API.

Confirmed bookings, manual blocks, and active guards all block dates using
half-open intervals. Pending, rejected, and cancelled bookings never do. A read
is advisory; write-time protection lives in ``app.availability_guards``.
"""

from datetime import date, timedelta
from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.database import Database
from pymongo.errors import PyMongoError

from .availability_guards import BOOKING, GUARDS_COLLECTION
from .booking_dates import BookingCreate
from .database import get_database
from .schemas import (
    AvailabilityCheck,
    AvailabilityQuery,
    AvailabilityResponse,
    UnavailableRange,
)

router = APIRouter(prefix="/listings", tags=["availability"])


def _validated_window(
    start_date: date | str, end_date: date | str
) -> tuple[date, date]:
    """Apply the shared date contract to a requested availability window."""
    window = BookingCreate(check_in=start_date, check_out=end_date)
    return window.check_in, window.check_out


def unavailable_ranges(
    db: Database,
    listing_id: ObjectId,
    start_date: date | str,
    end_date: date | str,
    exclude_booking_id: ObjectId | None = None,
) -> list[UnavailableRange]:
    """Return public unavailable ranges that overlap ``[start_date, end_date)``.

    Confirmed bookings, manual blocks and availability guards are included. A
    guard and its source record describe the same range, so the result is
    de-duplicated by range and status. Each result keeps the stored range
    boundaries; it is not clipped to the requested window.

    ``exclude_booking_id`` ignores that booking's confirmed record and guard.
    Confirming a booking uses it so an idempotent retry does not treat its own
    reservation as a foreign conflict.
    """
    window_start, window_end = _validated_window(start_date, end_date)
    start_text = window_start.isoformat()
    end_text = window_end.isoformat()

    ranges: dict[tuple[date, date, str], UnavailableRange] = {}

    def add_range(start: object, end: object, status: str) -> None:
        try:
            first = date.fromisoformat(str(start))
            last = date.fromisoformat(str(end))
        except ValueError:
            # Stored records are validated on write; malformed legacy values
            # must not break the whole availability response.
            return
        ranges.setdefault(
            (first, last, status),
            UnavailableRange(start_date=first, end_date=last, status=status),
        )

    booking_query: dict = {
        "listing_id": listing_id,
        "status": "confirmed",
        # Half-open overlap: existing_start < requested_end and
        # existing_end > requested_start.
        "check_in": {"$lt": end_text},
        "check_out": {"$gt": start_text},
    }
    if exclude_booking_id is not None:
        booking_query["_id"] = {"$ne": exclude_booking_id}

    for document in db.bookings.find(
        booking_query, {"check_in": 1, "check_out": 1}
    ):
        add_range(document["check_in"], document["check_out"], "confirmed")

    for document in db.blocked_dates.find(
        {
            "listing_id": listing_id,
            "start_date": {"$lt": end_text},
            "end_date": {"$gt": start_text},
        },
        {"start_date": 1, "end_date": 1},
    ):
        add_range(document["start_date"], document["end_date"], "blocked")

    # A guard may exist before its source record becomes active, or after a
    # failed cleanup. Treat its claim as active until reconciliation proves
    # otherwise. Guard ids and other internal fields are never returned.
    guard_query: dict = {
        "listing_id": listing_id,
        "occupied_dates": {"$elemMatch": {"$gte": start_text, "$lt": end_text}},
    }
    if exclude_booking_id is not None:
        guard_query["$nor"] = [
            {
                "resource_type": BOOKING,
                "resource_id": exclude_booking_id,
            }
        ]

    for guard in db[GUARDS_COLLECTION].find(
        guard_query, {"resource_type": 1, "occupied_dates": 1}
    ):
        dates = [
            value
            for value in guard.get("occupied_dates") or []
            if isinstance(value, str)
        ]
        if not dates:
            continue
        try:
            first = date.fromisoformat(min(dates))
            last = date.fromisoformat(max(dates)) + timedelta(days=1)
        except ValueError:
            continue
        status = "confirmed" if guard.get("resource_type") == BOOKING else "blocked"
        add_range(first, last, status)

    return sorted(
        ranges.values(),
        key=lambda item: (item.start_date, item.end_date, item.status),
    )


def conflict_detail(
    db: Database,
    listing_id: ObjectId,
    start_date: date | str,
    end_date: date | str,
    message: str,
    exclude_booking_id: ObjectId | None = None,
) -> dict:
    """Build the existing ``409`` detail shape for an availability conflict."""
    conflicts = unavailable_ranges(
        db,
        listing_id,
        start_date,
        end_date,
        exclude_booking_id=exclude_booking_id,
    )
    return {
        "message": message,
        "conflicts": [
            conflict.model_dump(mode="json") for conflict in conflicts
        ],
    }


def check_availability(
    db: Database,
    listing_id: ObjectId,
    check_in: date | str,
    check_out: date | str,
    exclude_booking_id: ObjectId | None = None,
) -> AvailabilityCheck:
    """Check a requested stay against confirmed bookings and manual blocks.

    The requested range is validated with the shared booking date contract. A
    successful result is advisory only; it does not reserve the dates.

    ``exclude_booking_id`` is used when confirming a booking so its own guard
    and confirmed record are not reported as a conflict.
    """
    conflicts = unavailable_ranges(
        db,
        listing_id,
        check_in,
        check_out,
        exclude_booking_id=exclude_booking_id,
    )
    return AvailabilityCheck(available=not conflicts, conflicts=conflicts)


@router.get("/{listing_id}/availability", response_model=AvailabilityResponse)
def get_listing_availability(
    listing_id: str,
    query: Annotated[AvailabilityQuery, Query()],
    db: Database = Depends(get_database),
):
    if not ObjectId.is_valid(listing_id):
        raise HTTPException(status_code=400, detail="Invalid listing id")

    listing_object_id = ObjectId(listing_id)
    try:
        listing = db.listings.find_one({"_id": listing_object_id}, {"_id": 1})
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")

    try:
        ranges = unavailable_ranges(
            db, listing_object_id, query.start_date, query.end_date
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return AvailabilityResponse(
        listing_id=listing_id,
        start_date=query.start_date,
        end_date=query.end_date,
        unavailable_ranges=ranges,
    )
