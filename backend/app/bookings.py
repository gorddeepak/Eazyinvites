"""Booking document model with a price and guest snapshot.

Amounts are whole Indian rupees; ``total_amount`` is the stored nightly price
times the number of nights. ``status`` and ``payment_status`` are independent.
"""

from datetime import datetime
from typing import Literal

from bson import ObjectId
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_serializer,
    model_validator,
)

from .booking_dates import BookingDates, nights_between
from .documents import ObjectIdField, utc_now

BookingStatus = Literal["pending", "confirmed", "rejected", "cancelled"]
PaymentStatus = Literal["unpaid", "paid"]
Currency = Literal["INR"]


class GuestSnapshot(BaseModel):
    """Guest contact details captured when the booking is created."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str = Field(min_length=1, max_length=30)
    message: str | None = Field(default=None, max_length=2000)

    def to_document(self) -> dict:
        return {
            "name": self.name,
            "email": str(self.email),
            "phone": self.phone,
            "message": self.message,
        }


class BookingDocument(BookingDates):
    """A validated booking ready to be written to the ``bookings`` collection.

    ``listing_id``, ``owner_id`` and ``guest_id`` are stored as ObjectIds. The
    future API must derive ``guest_id`` from the authenticated user and
    ``owner_id`` from the listing rather than trusting request values.

    ``created_at`` and ``updated_at`` are set when the model is built; a future
    write path must refresh ``updated_at`` whenever it changes a stored booking.
    """

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        arbitrary_types_allowed=True,
        populate_by_name=True,
    )

    # MongoDB assigns ``_id`` on insert. The alias keeps the stored field name
    # exact while letting Python code use ``id``.
    id: ObjectIdField | None = Field(default=None, alias="_id")

    listing_id: ObjectIdField
    owner_id: ObjectIdField
    guest_id: ObjectIdField

    guest: GuestSnapshot

    guests: int = Field(ge=1)
    price_per_night: int = Field(ge=0)
    total_amount: int | None = Field(default=None, ge=0)
    currency: Currency = "INR"

    status: BookingStatus = "pending"
    payment_status: PaymentStatus = "unpaid"

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    responded_at: datetime | None = None
    cancelled_at: datetime | None = None

    @model_validator(mode="after")
    def _validate_total_amount(self):
        # The stay validator has already ensured total_nights matches the dates.
        expected = self.price_per_night * nights_between(
            self.check_in, self.check_out
        )
        if self.total_amount is not None and self.total_amount != expected:
            raise ValueError(
                "total_amount must equal price_per_night multiplied by the "
                f"number of nights ({expected})"
            )
        self.total_amount = expected
        return self

    @field_serializer(
        "id", "listing_id", "owner_id", "guest_id", when_used="json"
    )
    def _serialize_object_id(self, value: ObjectId | None) -> str | None:
        return None if value is None else str(value)

    def to_document(self) -> dict:
        """MongoDB-ready fields using date-only strings and ObjectIds."""
        document = super().to_document()
        document.update(
            {
                "listing_id": self.listing_id,
                "owner_id": self.owner_id,
                "guest_id": self.guest_id,
                "guest": self.guest.to_document(),
                "guests": self.guests,
                "price_per_night": self.price_per_night,
                "total_amount": self.total_amount,
                "currency": self.currency,
                "status": self.status,
                "payment_status": self.payment_status,
                "created_at": self.created_at,
                "updated_at": self.updated_at,
                "responded_at": self.responded_at,
                "cancelled_at": self.cancelled_at,
            }
        )
        if self.id is not None:
            document["_id"] = self.id
        return document
