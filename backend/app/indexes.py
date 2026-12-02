"""Idempotent MongoDB index initialization.

Lookup indexes are best effort at startup. The unique multikey guard index on
``availability_guards (listing_id, occupied_dates)`` is the exception: it is the
write-time protection against overlapping stays.
"""

import logging

from pymongo import ASCENDING, DESCENDING
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError

from .database import get_database

logger = logging.getLogger(__name__)

# Explicit names keep the stored indexes predictable across deployments.
BOOKING_INDEXES = (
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
    """Create the unique guard index, raising if MongoDB cannot create it.

    The migration command uses this strict form so it cannot report success
    while the concurrency protection is missing. Startup uses the tolerant
    wrapper in :func:`ensure_indexes`.
    """
    db = get_database() if database is None else database
    db.availability_guards.create_index(
        list(GUARD_INDEX_KEYS), name=GUARD_INDEX_NAME, unique=True
    )


def _ensure_indexes(collection: Collection, specs: tuple) -> None:
    for name, keys in specs:
        try:
            collection.create_index(list(keys), name=name)
        except PyMongoError:
            # A missing index is a performance problem, not a reason to refuse
            # to start. The readiness probe already reports database outages.
            logger.warning("Could not create index %s", name, exc_info=True)


def ensure_indexes(database: Database | None = None) -> None:
    """Create the booking indexes on the application database.

    Pass a database in tests; production startup relies on the shared client.
    """
    db = get_database() if database is None else database
    _ensure_indexes(db.bookings, BOOKING_INDEXES)
    _ensure_indexes(db.blocked_dates, BLOCKED_DATE_INDEXES)
    try:
        ensure_guard_index(db)
    except PyMongoError:
        # A failed unique index is more serious than a missing lookup index,
        # but startup must still report readiness. The migration command is the
        # strict check and will fail until the data can support the index.
        logger.warning(
            "Could not create index %s", GUARD_INDEX_NAME, exc_info=True
        )
