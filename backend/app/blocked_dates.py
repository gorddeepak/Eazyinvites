"""Manual host block document using ``[start_date, end_date)``."""

from datetime import datetime
from typing import Literal

from bson import ObjectId
from pydantic import (
    ConfigDict,
    Field,
    field_serializer,
)

from .booking_dates import BlockedDateRange
from .documents import ObjectIdField, utc_now

BlockedDateReason = Literal[
    "maintenance",
    "personal",
    "external_booking",
    "other",
]


class BlockedDateDocument(BlockedDateRange):
    """A validated manual block ready for the ``blocked_dates`` collection."""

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

    reason: BlockedDateReason
    note: str | None = Field(default=None, max_length=1000)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_serializer("id", "listing_id", "owner_id", when_used="json")
    def _serialize_object_id(self, value: ObjectId | None) -> str | None:
        return None if value is None else str(value)

    def to_document(self) -> dict:
        """MongoDB-ready fields using date-only strings and ObjectIds."""
        document = super().to_document()
        document.update(
            {
                "listing_id": self.listing_id,
                "owner_id": self.owner_id,
                "reason": self.reason,
                "note": self.note,
                "created_at": self.created_at,
                "updated_at": self.updated_at,
            }
        )
        if self.id is not None:
            document["_id"] = self.id
        return document
