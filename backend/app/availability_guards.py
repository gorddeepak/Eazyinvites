"""Atomic availability guards for confirmed bookings and manual blocks.

One guard document lists every occupied night for one resource. A unique
compound multikey index on ``(listing_id, occupied_dates)`` rejects a second
guard that claims any of the same nights, even across racing processes.
Acquisition and release are ordered to fail closed.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from bson import ObjectId
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from .booking_dates import occupied_nights
from .documents import utc_now
from .indexes import (
    GUARD_INDEX_KEYS,
    GUARD_INDEX_NAME,
    ensure_guard_index,
)

GUARDS_COLLECTION = "availability_guards"
MIGRATION_MARKERS_COLLECTION = "migration_markers"
MIGRATION_MARKER_ID = "availability_guards_v1"

# Keep guards removed only after this grace period. It protects the short window
# between acquiring a guard and inserting or confirming its source record.
STALE_GUARD_GRACE_SECONDS = 300

BOOKING = "booking"
BLOCK = "blocked_date"
_RESOURCE_PREFIXES = {BOOKING: "booking", BLOCK: "block"}


class AvailabilityConflict(Exception):
    """Another active resource already claims one or more requested nights."""

    def __init__(self, listing_id: ObjectId, occupied_dates: Iterable[str]):
        self.listing_id = listing_id
        self.occupied_dates = sorted(set(occupied_dates))
        super().__init__("Those dates are already claimed for this listing")


class GuardIntegrityError(Exception):
    """A guard exists but does not match the resource it is supposed to protect."""


class GuardMigrationIncomplete(Exception):
    """Guarded writes must fail closed until the backfill has completed."""


def _as_object_id(value: object) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    if isinstance(value, str) and ObjectId.is_valid(value):
        return ObjectId(value)
    raise ValueError("must be an ObjectId or a 24-character hexadecimal string")


def _as_date(value: date | str) -> date:
    if isinstance(value, datetime):
        raise ValueError("dates must be date-only values, not datetimes")
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def occupied_date_strings(start_date: date | str, end_date: date | str) -> list[str]:
    """Return every occupied night as a ``YYYY-MM-DD`` string.

    The interval is half-open, so the end date is never included. The result is
    de-duplicated because MongoDB does not enforce uniqueness inside a single
    guard document.
    """
    start = _as_date(start_date)
    end = _as_date(end_date)
    return sorted({night.isoformat() for night in occupied_nights(start, end)})


def guard_id(resource_type: str, resource_id: ObjectId | str) -> str:
    """Return the deterministic guard identifier for a source resource."""
    try:
        prefix = _RESOURCE_PREFIXES[resource_type]
    except KeyError as exc:
        raise ValueError(f"unknown resource type: {resource_type}") from exc
    return f"{prefix}:{_as_object_id(resource_id)}"


def _same_resource(
    document: dict,
    listing_id: ObjectId,
    resource_type: str,
    resource_id: ObjectId,
) -> bool:
    return (
        document.get("listing_id") == listing_id
        and document.get("resource_type") == resource_type
        and document.get("resource_id") == resource_id
    )


def _dates_match(document: dict, occupied_dates: list[str]) -> bool:
    stored = document.get("occupied_dates")
    if not isinstance(stored, list):
        return False
    # Duplicates in a single document are a data-integrity problem even though
    # MongoDB itself allows them.
    return len(stored) == len(set(stored)) and set(stored) == set(occupied_dates)


def acquire_guard(
    db: Database,
    listing_id: ObjectId | str,
    resource_type: str,
    resource_id: ObjectId | str,
    start_date: date | str,
    end_date: date | str,
) -> str:
    """Claim every night of a resource for a listing.

    Returns the deterministic guard id. Re-acquiring the exact same resource and
    dates is idempotent. A different resource claiming any of the same nights
    raises :class:`AvailabilityConflict`; the same resource with different dates
    or listing information raises :class:`GuardIntegrityError`.
    """
    listing_object_id = _as_object_id(listing_id)
    resource_object_id = _as_object_id(resource_id)
    dates = occupied_date_strings(start_date, end_date)
    if not dates:
        raise ValueError("a guard must claim at least one night")

    identifier = guard_id(resource_type, resource_object_id)
    document = {
        "_id": identifier,
        "listing_id": listing_object_id,
        "resource_type": resource_type,
        "resource_id": resource_object_id,
        "occupied_dates": dates,
        "created_at": utc_now(),
    }

    try:
        db[GUARDS_COLLECTION].insert_one(document)
        return identifier
    except DuplicateKeyError:
        existing = db[GUARDS_COLLECTION].find_one({"_id": identifier})
        if existing is None:
            # The duplicate came from another guard's (listing_id, date) entry.
            raise AvailabilityConflict(listing_object_id, dates) from None
        if not _same_resource(
            existing, listing_object_id, resource_type, resource_object_id
        ) or not _dates_match(existing, dates):
            raise GuardIntegrityError(
                "The existing guard does not match its source resource"
            ) from None
        return identifier


def release_guard(
    db: Database,
    resource_type: str,
    resource_id: ObjectId | str,
) -> bool:
    """Remove the guard for one resource, returning whether it existed.

    The delete is scoped by both the deterministic id and the resource identity
    so a caller can never remove another resource's guard.
    """
    resource_object_id = _as_object_id(resource_id)
    result = db[GUARDS_COLLECTION].delete_one(
        {
            "_id": guard_id(resource_type, resource_object_id),
            "resource_type": resource_type,
            "resource_id": resource_object_id,
        }
    )
    return result.deleted_count > 0


def guard_migration_complete(db: Database) -> bool:
    """Return whether the availability guard backfill has completed."""
    marker = db[MIGRATION_MARKERS_COLLECTION].find_one(
        {"_id": MIGRATION_MARKER_ID}, {"status": 1}
    )
    return bool(marker and marker.get("status") == "complete")


def guard_index_ready(db: Database) -> bool:
    """Return whether the unique guard index exists with the expected keys."""
    information = db[GUARDS_COLLECTION].index_information()
    index = information.get(GUARD_INDEX_NAME)
    if not index or index.get("unique") is not True:
        return False
    keys = [tuple(pair) for pair in index.get("key", [])]
    return keys == list(GUARD_INDEX_KEYS)


def require_guard_migration(db: Database) -> None:
    """Raise when guarded writes must fail closed.

    Both the migration marker and the unique index are checked. A completed
    backfill without the index would silently allow overlapping claims, so it
    is treated as not ready.
    """
    if not guard_migration_complete(db):
        raise GuardMigrationIncomplete("Availability protection is not ready")
    if not guard_index_ready(db):
        raise GuardMigrationIncomplete(
            "The availability guard index is not ready"
        )


def _write_marker(
    db: Database,
    status: str,
    counts: dict,
    conflicts: list[dict],
) -> None:
    now = utc_now()
    update: dict = {
        "$set": {
            "status": status,
            "updated_at": now,
            "counts": counts,
            "conflicts": conflicts,
        },
        "$setOnInsert": {"created_at": now},
    }
    if status == "complete":
        update["$set"]["completed_at"] = now
    else:
        update["$unset"] = {"completed_at": ""}
    db[MIGRATION_MARKERS_COLLECTION].update_one(
        {"_id": MIGRATION_MARKER_ID}, update, upsert=True
    )


def _add_conflict(
    conflicts: dict,
    listing_id: object,
    resource_type: str,
    resource_id: object,
    occupied_dates: Iterable[str],
    overlapping_dates: Iterable[str] = (),
    reason: str | None = None,
) -> None:
    """Merge one conflicting resource into the migration report."""
    key = (resource_type, str(resource_id))
    entry = conflicts.setdefault(
        key,
        {
            "listing_id": str(listing_id),
            "resource_type": resource_type,
            "resource_id": str(resource_id),
            "occupied_dates": sorted(set(occupied_dates)),
            "overlapping_dates": set(),
            "reasons": [],
        },
    )
    entry["overlapping_dates"].update(overlapping_dates)
    if reason and reason not in entry["reasons"]:
        entry["reasons"].append(reason)


def _source_dates(resource_type: str, document: dict) -> list[str]:
    if resource_type == BOOKING:
        return occupied_date_strings(document["check_in"], document["check_out"])
    return occupied_date_strings(document["start_date"], document["end_date"])


def backfill_availability_guards(db: Database) -> dict:
    """Create guards for every existing confirmed booking and manual block.

    The migration is idempotent and safe to rerun. It never deletes or changes a
    source record. Legacy overlaps are reported for both resources and leave the
    migration marker incomplete so guarded writes keep failing closed.

    The unique guard index is created first; if existing guard data prevents
    that, the error propagates to the caller and the migration is not marked
    complete.
    """
    ensure_guard_index(db)

    counts = {
        "confirmed_bookings": 0,
        "manual_blocks": 0,
        "guards_created": 0,
        "guards_existing": 0,
    }
    conflicts: dict = {}

    resources: list[tuple[str, dict]] = [
        (BOOKING, document)
        for document in db.bookings.find(
            {"status": "confirmed"},
            {"_id": 1, "listing_id": 1, "check_in": 1, "check_out": 1},
        ).sort("_id", 1)
    ]
    resources.extend(
        (BLOCK, document)
        for document in db.blocked_dates.find(
            {},
            {"_id": 1, "listing_id": 1, "start_date": 1, "end_date": 1},
        ).sort("_id", 1)
    )

    for resource_type, document in resources:
        resource_id = document["_id"]
        listing_id = document.get("listing_id")

        if not isinstance(listing_id, ObjectId):
            _add_conflict(
                conflicts,
                listing_id,
                resource_type,
                resource_id,
                (),
                reason="source record has no valid listing_id",
            )
            continue

        try:
            dates = _source_dates(resource_type, document)
        except (KeyError, TypeError, ValueError):
            _add_conflict(
                conflicts,
                listing_id,
                resource_type,
                resource_id,
                (),
                reason="source record has invalid dates",
            )
            continue

        if not dates:
            _add_conflict(
                conflicts,
                listing_id,
                resource_type,
                resource_id,
                (),
                reason="source record occupies no nights",
            )
            continue

        if resource_type == BOOKING:
            counts["confirmed_bookings"] += 1
        else:
            counts["manual_blocks"] += 1

        identifier = guard_id(resource_type, resource_id)
        guard = {
            "_id": identifier,
            "listing_id": listing_id,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "occupied_dates": dates,
            "created_at": utc_now(),
        }

        try:
            db[GUARDS_COLLECTION].insert_one(guard)
            counts["guards_created"] += 1
            continue
        except DuplicateKeyError:
            pass

        existing = db[GUARDS_COLLECTION].find_one({"_id": identifier})
        if existing is not None:
            if _same_resource(
                existing, listing_id, resource_type, resource_id
            ) and _dates_match(existing, dates):
                counts["guards_existing"] += 1
            else:
                _add_conflict(
                    conflicts,
                    listing_id,
                    resource_type,
                    resource_id,
                    dates,
                    existing.get("occupied_dates") or (),
                    reason="existing guard does not match the source record",
                )
            continue

        # The duplicate came from a different guard that already claims one of
        # these nights. Report both sides without choosing a winner.
        overlapping_guards = list(
            db[GUARDS_COLLECTION].find(
                {
                    "listing_id": listing_id,
                    "occupied_dates": {"$in": dates},
                    "_id": {"$ne": identifier},
                },
                {"resource_type": 1, "resource_id": 1, "occupied_dates": 1},
            )
        )
        if not overlapping_guards:
            _add_conflict(
                conflicts,
                listing_id,
                resource_type,
                resource_id,
                dates,
                reason="guard index rejected the claim",
            )
            continue

        for other in overlapping_guards:
            other_dates = other.get("occupied_dates") or []
            overlap = sorted(set(dates) & set(other_dates))
            _add_conflict(
                conflicts,
                listing_id,
                resource_type,
                resource_id,
                dates,
                overlap,
                reason="overlaps another active resource",
            )
            _add_conflict(
                conflicts,
                listing_id,
                other.get("resource_type"),
                other.get("resource_id"),
                other_dates,
                overlap,
                reason="overlaps another active resource",
            )

    report = []
    for entry in conflicts.values():
        entry["overlapping_dates"] = sorted(entry["overlapping_dates"])
        report.append(entry)
    report.sort(
        key=lambda item: (
            item["listing_id"],
            item["resource_type"],
            item["resource_id"],
        )
    )

    completed = not report
    _write_marker(
        db,
        "complete" if completed else "incomplete",
        counts,
        report,
    )
    return {"completed": completed, "counts": counts, "conflicts": report}


def _guard_age_seconds(guard: dict, now: datetime) -> float | None:
    created_at = guard.get("created_at")
    if not isinstance(created_at, datetime):
        return None
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return (now - created_at).total_seconds()


def reconcile_stale_guards(
    db: Database,
    grace_seconds: int = STALE_GUARD_GRACE_SECONDS,
    now: datetime | None = None,
) -> dict:
    """Remove guards whose source record is inactive or missing.

    Every guard is checked against its own source record. A guard is only
    removed when the source is absent, cancelled, rejected, or (for a booking)
    still pending, and the guard is older than ``grace_seconds``. Recent guards
    are kept because creation and confirmation acquire the guard before writing
    the source record.

    Guards whose source still exists but whose listing or dates disagree are
    reported as integrity issues and kept, because removing them could make
    active dates bookable.
    """
    now = now or utc_now()
    removed: list[dict] = []
    issues: list[dict] = []
    kept = 0

    for guard in db[GUARDS_COLLECTION].find({}):
        identifier = guard.get("_id")
        resource_type = guard.get("resource_type")
        resource_id = guard.get("resource_id")
        listing_id = guard.get("listing_id")
        occupied_dates = guard.get("occupied_dates") or []

        if resource_type not in _RESOURCE_PREFIXES or not isinstance(
            resource_id, ObjectId
        ):
            issues.append(
                {
                    "guard_id": identifier,
                    "reason": "guard has an invalid resource identity",
                }
            )
            kept += 1
            continue

        if resource_type == BOOKING:
            source = db.bookings.find_one(
                {"_id": resource_id},
                {"listing_id": 1, "check_in": 1, "check_out": 1, "status": 1},
            )
            active = bool(
                source
                and source.get("listing_id") == listing_id
                and source.get("status") == "confirmed"
            )
        else:
            source = db.blocked_dates.find_one(
                {"_id": resource_id},
                {"listing_id": 1, "start_date": 1, "end_date": 1},
            )
            active = bool(source and source.get("listing_id") == listing_id)

        if active:
            try:
                source_dates = _source_dates(resource_type, source)
            except (KeyError, TypeError, ValueError):
                issues.append(
                    {
                        "guard_id": identifier,
                        "reason": "source record has invalid dates",
                    }
                )
                kept += 1
                continue
            if source_dates != occupied_dates:
                issues.append(
                    {
                        "guard_id": identifier,
                        "reason": "guard dates do not match the source record",
                    }
                )
                kept += 1
                continue
            kept += 1
            continue

        if source is not None and source.get("listing_id") != listing_id:
            issues.append(
                {
                    "guard_id": identifier,
                    "reason": "guard listing does not match the source record",
                }
            )
            kept += 1
            continue

        age = _guard_age_seconds(guard, now)
        if age is None:
            issues.append(
                {
                    "guard_id": identifier,
                    "reason": "guard has no usable created_at timestamp",
                }
            )
            kept += 1
            continue
        if age < grace_seconds:
            kept += 1
            continue

        result = db[GUARDS_COLLECTION].delete_one(
            {
                "_id": identifier,
                "resource_type": resource_type,
                "resource_id": resource_id,
            }
        )
        if result.deleted_count:
            removed.append(
                {
                    "guard_id": identifier,
                    "resource_type": resource_type,
                    "resource_id": str(resource_id),
                }
            )
        else:
            kept += 1

    return {"removed": removed, "kept": kept, "issues": issues}
