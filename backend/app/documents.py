"""Shared helpers for MongoDB document models.

Identifiers are BSON ObjectIds and timestamps are timezone-aware UTC datetimes.
"""

from datetime import datetime, timezone
from typing import Annotated

from bson import ObjectId
from pydantic import BeforeValidator


def utc_now() -> datetime:
    """Return the current UTC time, matching existing stored timestamps."""
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Attach an explicit UTC timezone to a stored timestamp.

    PyMongo reads BSON datetimes back as naive UTC, so an API response would
    otherwise serialise without an offset and be ambiguous to clients.
    """
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _object_id(value: object) -> ObjectId:
    """Accept an ObjectId or its 24-character hexadecimal string form."""
    if isinstance(value, ObjectId):
        return value
    if isinstance(value, str) and ObjectId.is_valid(value):
        return ObjectId(value)
    raise ValueError("must be a 24-character hexadecimal ObjectId")


# Stored documents keep real ObjectIds, exactly like listings, users and
# reviews. The validator only makes it convenient to build a model from JSON.
ObjectIdField = Annotated[ObjectId, BeforeValidator(_object_id)]
