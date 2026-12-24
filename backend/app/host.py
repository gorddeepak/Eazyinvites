"""Host dashboard APIs, scoped to the authenticated listing owner."""

import logging
from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from pymongo.errors import PyMongoError

from . import booking_dates, images
from .auth import get_current_user, require_trusted_origin
from .availability import check_availability, conflict_detail, unavailable_ranges
from .availability_guards import (
    BLOCK,
    BOOKING,
    GUARDS_COLLECTION,
    AvailabilityConflict,
    GuardIntegrityError,
    GuardMigrationIncomplete,
    acquire_guard,
    guard_id,
    release_guard,
    require_guard_migration,
)
from .blocked_dates import BlockedDateDocument
from .booking_dates import DateOnly, nights_between
from .bookings import BookingStatus
from .database import get_database
from .documents import as_utc, utc_now
from .listings import owned_listing
from .schemas import (
    HostBlockedDate,
    HostBlockedDateCreate,
    HostBooking,
    HostListingSummary,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/host", tags=["host"])

HOST_LISTING_FIELDS = {
    "title": 1,
    "archived": 1,
    "image": 1,
    "images.url": 1,
    "location": 1,
    "country": 1,
    "price": 1,
}

HOST_BOOKING_FIELDS = {
    "listing_id": 1,
    "check_in": 1,
    "check_out": 1,
    "total_nights": 1,
    "guests": 1,
    "guest": 1,
    "price_per_night": 1,
    "total_amount": 1,
    "currency": 1,
    "status": 1,
    "payment_status": 1,
    "created_at": 1,
    "responded_at": 1,
}

HOST_BLOCK_FIELDS = {
    "start_date": 1,
    "end_date": 1,
    "reason": 1,
    "note": 1,
    "created_at": 1,
}

DEFAULT_BOOKING_LIMIT = 200
MAX_BOOKING_LIMIT = 500


def _date_window(
    start_date: Annotated[DateOnly | None, Query()] = None,
    end_date: Annotated[DateOnly | None, Query()] = None,
) -> tuple[str, str] | None:
    """Validate an optional half-open date window shared by the list routes."""
    if start_date is None and end_date is None:
        return None
    if start_date is None or end_date is None:
        raise HTTPException(
            status_code=422,
            detail="Provide both start_date and end_date, or neither.",
        )
    if nights_between(start_date, end_date) < 1:
        raise HTTPException(
            status_code=422, detail="end_date must be later than start_date."
        )
    return start_date.isoformat(), end_date.isoformat()


def _host_listing(document: dict) -> dict:
    return {
        "id": str(document["_id"]),
        "title": document.get("title"),
        "archived": document.get("archived", False),
        "image_url": images.cover_image_url(document),
        "location": document.get("location"),
        "country": document.get("country"),
        "price": document.get("price"),
    }


def _host_booking(document: dict) -> dict:
    guest = document.get("guest")
    guest = guest if isinstance(guest, dict) else {}
    responded_at = document.get("responded_at")
    return {
        "id": str(document["_id"]),
        "listing_id": str(document["listing_id"]),
        "check_in": document["check_in"],
        "check_out": document["check_out"],
        "total_nights": document["total_nights"],
        "guests": document["guests"],
        "guest_name": guest.get("name"),
        "guest_email": guest.get("email"),
        "guest_phone": guest.get("phone"),
        "guest_message": guest.get("message"),
        "price_per_night": document["price_per_night"],
        "total_amount": document["total_amount"],
        "currency": document["currency"],
        "status": document["status"],
        "payment_status": document["payment_status"],
        "created_at": as_utc(document["created_at"]),
        "responded_at": as_utc(responded_at) if responded_at else None,
    }


def _host_block(document: dict) -> dict:
    return {
        "id": str(document["_id"]),
        "start_date": document["start_date"],
        "end_date": document["end_date"],
        "reason": document["reason"],
        "note": document.get("note"),
        "created_at": as_utc(document["created_at"]),
    }


def _host_booking_or_404(
    db: Database, listing: dict, booking_id: str
) -> dict:
    """Return a booking scoped to an already-authorized listing."""
    if not ObjectId.is_valid(booking_id):
        raise HTTPException(status_code=404, detail="Booking not found")
    try:
        document = db.bookings.find_one(
            {"_id": ObjectId(booking_id), "listing_id": listing["_id"]}
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    if document is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return document


def _reload_host_booking(db: Database, booking_id: ObjectId) -> dict:
    try:
        document = db.bookings.find_one(
            {"_id": booking_id}, HOST_BOOKING_FIELDS
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    if document is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return _host_booking(document)


def _require_guards_ready(db: Database) -> None:
    try:
        require_guard_migration(db)
    except GuardMigrationIncomplete as exc:
        raise HTTPException(
            status_code=503, detail="Availability protection is not ready"
        ) from exc
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


def _raise_conflict(
    db: Database,
    listing_id: ObjectId,
    start_date,
    end_date,
    message: str,
    exclude_booking_id: ObjectId | None = None,
) -> None:
    try:
        detail = conflict_detail(
            db,
            listing_id,
            start_date,
            end_date,
            message,
            exclude_booking_id=exclude_booking_id,
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    raise HTTPException(status_code=409, detail=detail)


def _release_booking_guard(db: Database, booking_id: ObjectId, detail: str) -> None:
    """Release a guard after its booking has become inactive."""
    try:
        release_guard(db, BOOKING, booking_id)
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail=detail) from exc


def _reject_overlapping_pending(
    db: Database, listing_id: ObjectId, booking: dict, now
) -> None:
    """Reject other pending requests that overlap a newly confirmed booking."""
    pending = list(
        db.bookings.find(
            {
                "listing_id": listing_id,
                "_id": {"$ne": booking["_id"]},
                "status": "pending",
                # Half-open overlap with the confirmed stay.
                "check_in": {"$lt": booking["check_out"]},
                "check_out": {"$gt": booking["check_in"]},
            },
            {"_id": 1},
        )
    )
    if not pending:
        return

    pending_ids = [document["_id"] for document in pending]
    db.bookings.update_many(
        {"_id": {"$in": pending_ids}, "status": "pending"},
        {
            "$set": {
                "status": "rejected",
                "responded_at": now,
                "updated_at": now,
            }
        },
    )

    guarded_ids = [
        guard["resource_id"]
        for guard in db[GUARDS_COLLECTION].find(
            {
                "resource_type": BOOKING,
                "resource_id": {"$in": pending_ids},
            },
            {"resource_id": 1},
        )
    ]
    for resource_id in guarded_ids:
        current = db.bookings.find_one({"_id": resource_id}, {"status": 1})
        if current is None or current.get("status") == "rejected":
            try:
                release_guard(db, BOOKING, resource_id)
            except PyMongoError:
                logger.warning(
                    "Could not release guard for rejected booking %s",
                    resource_id,
                    exc_info=True,
                )


@router.get("/listings", response_model=list[HostListingSummary])
def list_host_listings(
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    """Return the authenticated host's own properties, oldest name first."""
    try:
        documents = db.listings.find(
            {"owner": user["_id"]}, HOST_LISTING_FIELDS
        ).sort("title", ASCENDING)
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return [_host_listing(document) for document in documents]


@router.get(
    "/listings/{listing_id}/bookings", response_model=list[HostBooking]
)
def list_host_bookings(
    listing_id: str,
    window: tuple[str, str] | None = Depends(_date_window),
    status: Annotated[BookingStatus | None, Query()] = None,
    before: str | None = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_BOOKING_LIMIT)
    ] = DEFAULT_BOOKING_LIMIT,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    """Return bookings for one property, newest request first."""
    listing = owned_listing(db, listing_id, user, include_archived=True)

    query: dict = {"listing_id": listing["_id"]}
    if window is not None:
        start_text, end_text = window
        query["check_in"] = {"$lt": end_text}
        query["check_out"] = {"$gt": start_text}
    if status is not None:
        query["status"] = status
    if before:
        cursor = _host_booking_or_404(db, listing, before)
        query["$or"] = [
            {"created_at": {"$lt": cursor["created_at"]}},
            {"created_at": cursor["created_at"], "_id": {"$lt": cursor["_id"]}},
        ]

    try:
        documents = list(
            db.bookings.find(query, HOST_BOOKING_FIELDS)
            .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
            .limit(limit)
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return [_host_booking(document) for document in documents]


@router.get(
    "/listings/{listing_id}/blocked-dates",
    response_model=list[HostBlockedDate],
)
def list_host_blocked_dates(
    listing_id: str,
    window: tuple[str, str] | None = Depends(_date_window),
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    """Return manual blocks for one property, in calendar order."""
    listing = owned_listing(db, listing_id, user, include_archived=True)

    query: dict = {"listing_id": listing["_id"]}
    if window is not None:
        start_text, end_text = window
        query["start_date"] = {"$lt": end_text}
        query["end_date"] = {"$gt": start_text}

    try:
        documents = list(
            db.blocked_dates.find(query, HOST_BLOCK_FIELDS).sort(
                [("start_date", ASCENDING), ("_id", ASCENDING)]
            )
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return [_host_block(document) for document in documents]


@router.post(
    "/listings/{listing_id}/blocked-dates",
    response_model=HostBlockedDate,
    status_code=201,
)
def create_host_blocked_date(
    listing_id: str,
    payload: HostBlockedDateCreate,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Create a manual block unless an active resource overlaps it."""
    listing = owned_listing(db, listing_id, user)
    _require_guards_ready(db)

    try:
        conflicts = unavailable_ranges(
            db, listing["_id"], payload.start_date, payload.end_date
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if conflicts:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Those dates cannot be blocked",
                "conflicts": [
                    conflict.model_dump(mode="json") for conflict in conflicts
                ],
            },
        )

    block_id = ObjectId()
    block = BlockedDateDocument(
        id=block_id,
        listing_id=listing["_id"],
        owner_id=user["_id"],
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        note=payload.note,
    )
    document = block.to_document()

    try:
        acquire_guard(
            db,
            listing["_id"],
            BLOCK,
            block_id,
            payload.start_date,
            payload.end_date,
        )
    except AvailabilityConflict:
        _raise_conflict(
            db,
            listing["_id"],
            payload.start_date,
            payload.end_date,
            "Those dates cannot be blocked",
        )
    except GuardIntegrityError as exc:
        raise HTTPException(
            status_code=503, detail="Availability data is inconsistent"
        ) from exc
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    try:
        db.blocked_dates.insert_one(document)
        if not db.listings.find_one({"_id": listing["_id"], "archived": {"$ne": True}}, {"_id": 1}):
            db.blocked_dates.delete_one({"_id": block_id})
            release_guard(db, BLOCK, block_id)
            raise HTTPException(status_code=409, detail="This stay is no longer available.")
    except PyMongoError as exc:
        try:
            if db.blocked_dates.find_one({"_id": block_id}, {"_id": 1}) is None:
                release_guard(db, BLOCK, block_id)
        except PyMongoError:
            pass
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return _host_block({"_id": block_id, **document})


@router.delete("/listings/{listing_id}/blocked-dates/{block_id}")
def delete_host_blocked_date(
    listing_id: str,
    block_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Remove one manual block so those nights become bookable again."""
    listing = owned_listing(db, listing_id, user)

    if not ObjectId.is_valid(block_id):
        raise HTTPException(status_code=404, detail="Blocked date not found")

    block_object_id = ObjectId(block_id)
    try:
        result = db.blocked_dates.delete_one(
            {
                "_id": block_object_id,
                "listing_id": listing["_id"],
            }
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.deleted_count == 0:
        try:
            leftover = db[GUARDS_COLLECTION].find_one(
                {
                    "_id": guard_id(BLOCK, block_object_id),
                    "listing_id": listing["_id"],
                },
                {"_id": 1},
            )
            if leftover is not None:
                release_guard(db, BLOCK, block_object_id)
                return {"ok": True}
        except PyMongoError as exc:
            raise HTTPException(
                status_code=503, detail="Database unavailable"
            ) from exc
        raise HTTPException(status_code=404, detail="Blocked date not found")

    try:
        release_guard(db, BLOCK, block_object_id)
    except PyMongoError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Block deleted, but availability cleanup failed. "
                "Retry the request."
            ),
        ) from exc

    return {"ok": True}


@router.post(
    "/listings/{listing_id}/bookings/{booking_id}/accept",
    response_model=HostBooking,
)
def accept_host_booking(
    listing_id: str,
    booking_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Confirm a pending booking and reject overlapping pending requests."""
    listing = owned_listing(db, listing_id, user)
    booking = _host_booking_or_404(db, listing, booking_id)
    _require_guards_ready(db)

    booking_object_id = booking["_id"]
    now = utc_now()
    status = booking.get("status")

    if status not in {"pending", "confirmed"}:
        raise HTTPException(status_code=409, detail="Booking is no longer pending")
    if status == "pending":
        if booking["check_in"] < booking_dates.booking_today().isoformat():
            raise HTTPException(status_code=409, detail="The check-in date has passed.")
        capacity = listing.get("max_guests")
        if capacity is not None and (isinstance(capacity, bool) or not isinstance(capacity, int) or booking["guests"] > capacity):
            raise HTTPException(status_code=409, detail="This request exceeds the current guest limit.")

    try:
        availability = check_availability(
            db,
            listing["_id"],
            booking["check_in"],
            booking["check_out"],
            exclude_booking_id=booking_object_id,
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if not availability.available:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Those dates are not available",
                "conflicts": [
                    conflict.model_dump(mode="json")
                    for conflict in availability.conflicts
                ],
            },
        )

    try:
        acquire_guard(
            db,
            listing["_id"],
            BOOKING,
            booking_object_id,
            booking["check_in"],
            booking["check_out"],
        )
    except AvailabilityConflict:
        _raise_conflict(
            db,
            listing["_id"],
            booking["check_in"],
            booking["check_out"],
            "Those dates are not available",
            exclude_booking_id=booking_object_id,
        )
    except GuardIntegrityError as exc:
        raise HTTPException(
            status_code=503, detail="Availability data is inconsistent"
        ) from exc
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    try:
        result = db.bookings.update_one(
            {
                "_id": booking_object_id,
                "listing_id": listing["_id"],
                # Only the winner changes the timestamp. Retries verify the current state below.
                "status": "pending",
            },
            {
                "$set": {
                    "status": "confirmed",
                    "responded_at": now,
                    "updated_at": now,
                }
            },
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.modified_count == 0:
        try:
            current = db.bookings.find_one(
                {"_id": booking_object_id}, {"status": 1}
            )
        except PyMongoError as exc:
            raise HTTPException(
                status_code=503, detail="Database unavailable"
            ) from exc

        if current is None:
            try:
                release_guard(db, BOOKING, booking_object_id)
            except PyMongoError:
                pass
            raise HTTPException(status_code=404, detail="Booking not found")

        if current.get("status") != "confirmed":
            _release_booking_guard(
                db,
                booking_object_id,
                "Availability cleanup failed. Retry the request.",
            )
            raise HTTPException(
                status_code=409, detail="Booking is no longer pending"
            )

    try:
        _reject_overlapping_pending(db, listing["_id"], booking, now)
    except PyMongoError as exc:
        raise HTTPException(
            status_code=503,
            detail="Booking confirmed. Cleanup of overlapping requests failed. Retry acceptance.",
        ) from exc

    confirmed = _reload_host_booking(db, booking_object_id)
    if confirmed["status"] != "confirmed":
        raise HTTPException(status_code=409, detail="Booking is no longer confirmed.")
    return confirmed


@router.post(
    "/listings/{listing_id}/bookings/{booking_id}/reject",
    response_model=HostBooking,
)
def reject_host_booking(
    listing_id: str,
    booking_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Reject a pending booking without changing its payment status."""
    listing = owned_listing(db, listing_id, user)
    booking = _host_booking_or_404(db, listing, booking_id)

    booking_object_id = booking["_id"]
    status = booking.get("status")

    if status == "rejected":
        _release_booking_guard(
            db,
            booking_object_id,
            "Booking rejected, but availability cleanup failed. "
            "Retry the request.",
        )
        raise HTTPException(status_code=409, detail="Booking is already rejected")

    if status == "cancelled":
        _release_booking_guard(
            db,
            booking_object_id,
            "Booking cancelled, but availability cleanup failed. "
            "Retry the request.",
        )
        raise HTTPException(status_code=409, detail="Booking is already cancelled")

    if status != "pending":
        raise HTTPException(
            status_code=409, detail="Only pending bookings can be rejected"
        )

    now = utc_now()
    try:
        result = db.bookings.update_one(
            {
                "_id": booking_object_id,
                "listing_id": listing["_id"],
                "status": "pending",
            },
            {
                "$set": {
                    "status": "rejected",
                    "responded_at": now,
                    "updated_at": now,
                }
            },
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.modified_count == 0:
        try:
            current = db.bookings.find_one(
                {"_id": booking_object_id}, {"status": 1}
            )
        except PyMongoError as exc:
            raise HTTPException(
                status_code=503, detail="Database unavailable"
            ) from exc
        if current is None:
            raise HTTPException(status_code=404, detail="Booking not found")
        if current.get("status") in {"rejected", "cancelled"}:
            _release_booking_guard(
                db,
                booking_object_id,
                "Booking is inactive, but availability cleanup failed. "
                "Retry the request.",
            )
        raise HTTPException(
            status_code=409, detail="Booking is no longer pending"
        )

    _release_booking_guard(
        db,
        booking_object_id,
        "Booking rejected, but availability cleanup failed. Retry the request.",
    )
    return _reload_host_booking(db, booking_object_id)


@router.post(
    "/listings/{listing_id}/bookings/{booking_id}/cancel",
    response_model=HostBooking,
)
def cancel_host_booking(
    listing_id: str,
    booking_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Cancel a confirmed booking owned by this host."""
    listing = owned_listing(db, listing_id, user)
    booking = _host_booking_or_404(db, listing, booking_id)

    booking_object_id = booking["_id"]
    status = booking.get("status")

    if status == "cancelled":
        _release_booking_guard(
            db,
            booking_object_id,
            "Booking cancelled, but availability cleanup failed. "
            "Retry the request.",
        )
        return _reload_host_booking(db, booking_object_id)

    if status == "pending":
        raise HTTPException(
            status_code=409,
            detail="Pending bookings must be rejected, not cancelled",
        )

    if status == "confirmed" and booking["check_out"] <= booking_dates.booking_today().isoformat():
        raise HTTPException(status_code=409, detail="Completed stays cannot be cancelled.")

    if status != "confirmed":
        raise HTTPException(
            status_code=409,
            detail="Only confirmed bookings can be cancelled by the host",
        )

    now = utc_now()
    try:
        result = db.bookings.update_one(
            {
                "_id": booking_object_id,
                "listing_id": listing["_id"],
                "status": "confirmed",
            },
            {
                "$set": {
                    "status": "cancelled",
                    "cancelled_at": now,
                    "updated_at": now,
                }
            },
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.modified_count == 0:
        try:
            current = db.bookings.find_one(
                {"_id": booking_object_id}, {"status": 1}
            )
        except PyMongoError as exc:
            raise HTTPException(
                status_code=503, detail="Database unavailable"
            ) from exc
        if current is None:
            raise HTTPException(status_code=404, detail="Booking not found")
        if current.get("status") == "cancelled":
            _release_booking_guard(
                db,
                booking_object_id,
                "Booking cancelled, but availability cleanup failed. "
                "Retry the request.",
            )
            return _reload_host_booking(db, booking_object_id)
        raise HTTPException(
            status_code=409,
            detail="Only confirmed bookings can be cancelled by the host",
        )

    # Change the source to inactive before releasing the guard.
    _release_booking_guard(
        db,
        booking_object_id,
        "Booking cancelled, but availability cleanup failed. Retry the request.",
    )
    return _reload_host_booking(db, booking_object_id)
