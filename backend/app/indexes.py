"""Idempotent MongoDB index initialization."""

import logging

from pymongo import ASCENDING, DESCENDING
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError

from .database import get_database

logger = logging.getLogger(__name__)

# Explicit names keep the stored indexes predictable across deployments.
BOOKING_INDEXES = (
    ("bookings_listing_recent", (("listing_id", ASCENDING), ("created_at", DESCENDING), ("_id", DESCENDING))),
    (
        "bookings_guest_id_created_at",
        (("guest_id", ASCENDING), ("created_at", DESCENDING)),
    ),
    (
        "bookings_owner_id_created_at",
        (("owner_id", ASCENDING), ("created_at", DESCENDING)),
    ),
    (
        "bookings_listing_id_status_check_in",
        (
            ("listing_id", ASCENDING),
            ("status", ASCENDING),
            ("check_in", ASCENDING),
        ),
    ),
)

BLOCKED_DATE_INDEXES = (
    (
        "blocked_dates_listing_id_start_date",
        (("listing_id", ASCENDING), ("start_date", ASCENDING)),
    ),
    (
        "blocked_dates_owner_id_created_at",
        (("owner_id", ASCENDING), ("created_at", DESCENDING)),
    ),
)

GUARD_INDEX_NAME = "availability_guards_listing_date_unique"
GUARD_INDEX_KEYS = (("listing_id", ASCENDING), ("occupied_dates", ASCENDING))


def ensure_guard_index(database: Database | None = None) -> None:
    """Create the unique guard index, raising if MongoDB cannot create it."""
    db = get_database() if database is None else database
    db.availability_guards.create_index(
        list(GUARD_INDEX_KEYS), name=GUARD_INDEX_NAME, unique=True
    )


def _ensure_indexes(collection: Collection, specs: tuple) -> None:
    for name, keys in specs:
        try:
            collection.create_index(list(keys), name=name)
        except PyMongoError:
            logger.warning("Could not create index %s", name, exc_info=True)


def ensure_indexes(database: Database | None = None) -> None:
    """Create the booking indexes on the application database."""
    db = get_database() if database is None else database
    # Fail startup if a required uniqueness constraint cannot be installed.
    db.reviews.create_index(
        [("listing_id", ASCENDING), ("author", ASCENDING)],
        unique=True, partialFilterExpression={"listing_id": {"$type": "objectId"}},
    )
    db.users.create_index("username", unique=True)
    db.bookings.create_index(
        [("guest_id", ASCENDING), ("request_id", ASCENDING)],
        unique=True, partialFilterExpression={"request_id": {"$type": "string"}},
    )
    _ensure_indexes(db.listings, (("listings_owner_title", (("owner", ASCENDING), ("title", ASCENDING))),))
    _ensure_indexes(db.bookings, BOOKING_INDEXES)
    _ensure_indexes(db.blocked_dates, BLOCKED_DATE_INDEXES)
    try:
        ensure_guard_index(db)
    except PyMongoError:
        logger.warning(
            "Could not create index %s", GUARD_INDEX_NAME, exc_info=True
        )
