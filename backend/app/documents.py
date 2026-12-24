"""Shared helpers for MongoDB document models."""

from datetime import datetime, timezone
from typing import Annotated

from bson import ObjectId
from pydantic import BeforeValidator


def utc_now() -> datetime:
    """Return the current UTC time, matching existing stored timestamps."""
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Attach an explicit UTC timezone to a stored timestamp."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _object_id(value: object) -> ObjectId:
    """Accept an ObjectId or its 24-character hexadecimal string form."""
    if isinstance(value, ObjectId):
        return value
    if isinstance(value, str) and ObjectId.is_valid(value):
        return ObjectId(value)
    raise ValueError("must be a 24-character hexadecimal ObjectId")


ObjectIdField = Annotated[ObjectId, BeforeValidator(_object_id)]
