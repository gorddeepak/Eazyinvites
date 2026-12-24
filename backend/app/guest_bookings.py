"""Guest booking APIs."""

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pymongo import DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from . import booking_dates, images
from .auth import get_current_user, require_trusted_origin
from .availability import check_availability
from .availability_guards import BOOKING, release_guard
from .bookings import BookingDocument, GuestSnapshot
from .database import get_database
from .documents import as_utc, utc_now
from .schemas import BookingCreateRequest, BookingPublic

router = APIRouter(tags=["bookings"])

# Only these fields are needed to build a public booking response.
BOOKING_PUBLIC_FIELDS = {
    "listing_id": 1,
    "listing_title": 1,
    "check_in": 1,
    "check_out": 1,
    "total_nights": 1,
    "guests": 1,
    "price_per_night": 1,
    "total_amount": 1,
    "currency": 1,
    "status": 1,
    "payment_status": 1,
    "created_at": 1,
}

LISTING_PUBLIC_FIELDS = {"title": 1, "image": 1, "images.url": 1}


def _public_booking(document: dict, listing: dict | None) -> dict:
    listing = listing or {}
    return {
        "id": str(document["_id"]),
        "listing_id": str(document["listing_id"]),
        "listing_title": listing.get("title") or document.get("listing_title"),
        "listing_image_url": images.cover_image_url(listing),
        "check_in": document["check_in"],
        "check_out": document["check_out"],
        "total_nights": document["total_nights"],
        "guests": document["guests"],
        "price_per_night": document["price_per_night"],
        "total_amount": document["total_amount"],
        "currency": document["currency"],
        "status": document["status"],
        "payment_status": document["payment_status"],
        "created_at": as_utc(document["created_at"]),
    }


def _listings_by_id(db: Database, documents: list[dict]) -> dict:
    listing_ids = {
        document.get("listing_id")
        for document in documents
        if isinstance(document.get("listing_id"), ObjectId)
    }
    if not listing_ids:
        return {}
    return {
        listing["_id"]: listing
        for listing in db.listings.find(
            {"_id": {"$in": list(listing_ids)}}, LISTING_PUBLIC_FIELDS
        )
    }


def _booking_response(db: Database, booking_id: ObjectId) -> dict:
    """Build a public response for one booking by its id."""
    try:
        document = db.bookings.find_one(
            {"_id": booking_id}, BOOKING_PUBLIC_FIELDS
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Booking not found")

        listing_id = document.get("listing_id")
        listing = (
            db.listings.find_one({"_id": listing_id}, LISTING_PUBLIC_FIELDS)
            if isinstance(listing_id, ObjectId)
            else None
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return _public_booking(document, listing)


def _release_cancelled_guard(db: Database, booking_id: ObjectId) -> None:
    """Release a guard after its booking is already cancelled."""
    try:
        release_guard(db, BOOKING, booking_id)
    except PyMongoError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Booking cancelled, but availability cleanup failed. "
                "Retry the request."
            ),
        ) from exc


@router.post(
    "/listings/{listing_id}/bookings",
    response_model=BookingPublic,
    status_code=201,
)
def create_booking(
    listing_id: str,
    payload: BookingCreateRequest,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    if not ObjectId.is_valid(listing_id):
        raise HTTPException(status_code=400, detail="Invalid listing id")

    def previous_request():
        prior = db.bookings.find_one({"guest_id": user["_id"], "request_id": payload.request_id})
        if prior is None:
            return None
        if (
            prior["listing_id"] != ObjectId(listing_id)
            or prior["check_in"] != payload.check_in.isoformat()
            or prior["check_out"] != payload.check_out.isoformat()
            or prior["guests"] != payload.guests
            or prior["guest"]["phone"] != payload.guest_phone
            or prior["guest"].get("message") != payload.guest_message
        ):
            raise HTTPException(status_code=409, detail="Request ID already used.")
        return _booking_response(db, prior["_id"])

    if payload.request_id:
        prior = previous_request()
        if prior:
            return prior

    if payload.check_in < booking_dates.booking_today():
        raise HTTPException(
            status_code=422, detail="Choose dates from today onwards (India time)."
        )

    listing_object_id = ObjectId(listing_id)
    try:
        listing = db.listings.find_one(
            {"_id": listing_object_id, "archived": {"$ne": True}},
            {**LISTING_PUBLIC_FIELDS, "price": 1, "owner": 1, "max_guests": 1},
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")

    owner_id = listing.get("owner")
    if not isinstance(owner_id, ObjectId):
        raise HTTPException(
            status_code=409, detail="Listing cannot accept bookings"
        )

    if owner_id == user["_id"]:
        raise HTTPException(status_code=409, detail="You cannot book your own stay.")

    price = listing.get("price")
    if isinstance(price, bool) or not isinstance(price, int) or price < 0:
        raise HTTPException(
            status_code=409, detail="Listing price is not available"
        )

    max_guests = listing.get("max_guests")
    capacity_known = (
        not isinstance(max_guests, bool)
        and isinstance(max_guests, int)
        and max_guests >= 1
    )
    if not capacity_known:
        raise HTTPException(
            status_code=422,
            detail=(
                "Guest capacity has not been provided for this stay, so "
                "booking requests cannot be accepted. Contact the host for "
                "details."
            ),
        )

    if payload.guests > max_guests:
        raise HTTPException(
            status_code=422,
            detail=(
                f"This stay allows a maximum of {max_guests} "
                f"{'guest' if max_guests == 1 else 'guests'}. "
                "Reduce the guest count and try again."
            ),
        )

    try:
        availability = check_availability(
            db, listing_object_id, payload.check_in, payload.check_out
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

    # The guest, owner, price and totals all come from trusted server data.
    booking = BookingDocument(
        listing_id=listing_object_id,
        owner_id=owner_id,
        guest_id=user["_id"],
        guest=GuestSnapshot(
            name=user["username"],
            email=user["email"],
            phone=payload.guest_phone,
            message=payload.guest_message,
        ),
        check_in=payload.check_in,
        check_out=payload.check_out,
        guests=payload.guests,
        price_per_night=price,
    )
    document = booking.to_document()
    document["listing_title"] = listing.get("title")
    if payload.request_id:
        document["request_id"] = payload.request_id

    try:
        result = db.bookings.insert_one(document)
        # A host may retire the listing while this request is being prepared.
        if not db.listings.find_one({"_id": listing_object_id, "archived": {"$ne": True}}, {"_id": 1}):
            db.bookings.delete_one({"_id": result.inserted_id, "status": "pending"})
            raise HTTPException(status_code=409, detail="This stay is no longer available.")
        # An accept may have finished its overlapping-request cleanup before our insert.
        if not check_availability(db, listing_object_id, payload.check_in, payload.check_out,
                                  exclude_booking_id=result.inserted_id).available:
            db.bookings.update_one(
                {"_id": result.inserted_id, "status": "pending"},
                {"$set": {"status": "rejected", "responded_at": utc_now(), "updated_at": utc_now()}},
            )
            raise HTTPException(status_code=409, detail="Those dates are no longer available.")
    except DuplicateKeyError:
        if payload.request_id:
            prior = previous_request()
            if prior:
                return prior
        raise
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return _public_booking({"_id": result.inserted_id, **document}, listing)


# Declared before /bookings/{booking_id} so "me" is not parsed as an id.
@router.get("/bookings/me", response_model=list[BookingPublic])
def list_my_bookings(
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    try:
        documents = list(
            db.bookings.find(
                {"guest_id": user["_id"]}, BOOKING_PUBLIC_FIELDS
            ).sort("created_at", DESCENDING)
        )
        listings = _listings_by_id(db, documents)
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return [
        _public_booking(document, listings.get(document.get("listing_id")))
        for document in documents
    ]


@router.get("/bookings/{booking_id}", response_model=BookingPublic)
def get_my_booking(
    booking_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    if not ObjectId.is_valid(booking_id):
        raise HTTPException(status_code=404, detail="Booking not found")

    try:
        document = db.bookings.find_one(
            {"_id": ObjectId(booking_id), "guest_id": user["_id"]},
            BOOKING_PUBLIC_FIELDS,
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Booking not found")

        listing_id = document.get("listing_id")
        listing = (
            db.listings.find_one(
                {"_id": listing_id}, LISTING_PUBLIC_FIELDS
            )
            if isinstance(listing_id, ObjectId)
            else None
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return _public_booking(document, listing)


@router.post("/bookings/{booking_id}/cancel", response_model=BookingPublic)
def cancel_my_booking(
    booking_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Cancel the authenticated guest's pending or confirmed booking."""
    if not ObjectId.is_valid(booking_id):
        raise HTTPException(status_code=404, detail="Booking not found")

    booking_object_id = ObjectId(booking_id)
    try:
        document = db.bookings.find_one(
            {"_id": booking_object_id, "guest_id": user["_id"]}
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if document is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    status = document.get("status")

    if status == "cancelled":
        _release_cancelled_guard(db, booking_object_id)
        return _booking_response(db, booking_object_id)

    if status == "confirmed" and document["check_out"] <= booking_dates.booking_today().isoformat():
        raise HTTPException(status_code=409, detail="Completed stays cannot be cancelled.")

    if status == "rejected":
        raise HTTPException(
            status_code=409, detail="Booking cannot be cancelled"
        )

    if status not in {"pending", "confirmed"}:
        raise HTTPException(
            status_code=409, detail="Booking cannot be cancelled"
        )

    now = utc_now()
    try:
        result = db.bookings.update_one(
            {
                "_id": booking_object_id,
                "guest_id": user["_id"],
                "status": {"$in": ["pending", "confirmed"]},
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
                {"_id": booking_object_id, "guest_id": user["_id"]},
                {"status": 1},
            )
        except PyMongoError as exc:
            raise HTTPException(
                status_code=503, detail="Database unavailable"
            ) from exc
        if current is None:
            raise HTTPException(status_code=404, detail="Booking not found")
        if current.get("status") == "cancelled":
            _release_cancelled_guard(db, booking_object_id)
            return _booking_response(db, booking_object_id)
        raise HTTPException(
            status_code=409, detail="Booking cannot be cancelled"
        )

    _release_cancelled_guard(db, booking_object_id)
    return _booking_response(db, booking_object_id)
