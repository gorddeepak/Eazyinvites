"""Availability guard, backfill and reconciliation tests."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from bson import ObjectId

from app.availability import unavailable_ranges
from app.availability_guards import (
    BLOCK,
    BOOKING,
    GUARDS_COLLECTION,
    MIGRATION_MARKER_ID,
    MIGRATION_MARKERS_COLLECTION,
    AvailabilityConflict,
    GuardIntegrityError,
    GuardMigrationIncomplete,
    acquire_guard,
    backfill_availability_guards,
    guard_id,
    guard_index_ready,
    guard_migration_complete,
    occupied_date_strings,
    reconcile_stale_guards,
    release_guard,
    require_guard_migration,
)
from app.indexes import GUARD_INDEX_NAME, ensure_guard_index


@pytest.fixture
def migration_db(database):
    """A throwaway database for backfill tests."""
    name = f"homestay_guard_test_{uuid4().hex[:16]}"
    db = database.client[name]
    ensure_guard_index(db)
    yield db
    database.client.drop_database(name)


@pytest.fixture
def listing_id():
    return ObjectId()


def insert_booking(
    db,
    listing,
    check_in,
    check_out,
    status="confirmed",
):
    booking_id = ObjectId()
    db.bookings.insert_one(
        {
            "_id": booking_id,
            "listing_id": listing,
            "status": status,
            "check_in": check_in,
            "check_out": check_out,
        }
    )
    return booking_id


def insert_block(db, listing, start_date, end_date):
    block_id = ObjectId()
    db.blocked_dates.insert_one(
        {
            "_id": block_id,
            "listing_id": listing,
            "start_date": start_date,
            "end_date": end_date,
        }
    )
    return block_id


# Date and identifier helpers


def test_occupied_dates_are_half_open_and_unique():
    assert occupied_date_strings("2026-11-03", "2026-11-05") == [
        "2026-11-03",
        "2026-11-04",
    ]
    assert occupied_date_strings("2026-11-05", "2026-11-06") == [
        "2026-11-05"
    ]
    assert occupied_date_strings("2026-11-05", "2026-11-03") == []


def test_guard_ids_are_deterministic():
    resource_id = ObjectId()

    assert guard_id(BOOKING, resource_id) == f"booking:{resource_id}"
    assert guard_id(BLOCK, resource_id) == f"block:{resource_id}"
    assert guard_id(BOOKING, str(resource_id)) == f"booking:{resource_id}"


# Acquire and release


def test_acquire_and_release_guard(migration_db, listing_id):
    booking_id = ObjectId()

    identifier = acquire_guard(
        migration_db, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-05"
    )

    stored = migration_db[GUARDS_COLLECTION].find_one({"_id": identifier})
    assert stored["listing_id"] == listing_id
    assert stored["resource_type"] == BOOKING
    assert stored["resource_id"] == booking_id
    assert stored["occupied_dates"] == ["2026-11-03", "2026-11-04"]
    assert isinstance(stored["created_at"], datetime)

    assert release_guard(migration_db, BOOKING, booking_id) is True
    assert migration_db[GUARDS_COLLECTION].find_one({"_id": identifier}) is None
    assert release_guard(migration_db, BOOKING, booking_id) is False


def test_repeated_acquisition_is_idempotent(migration_db, listing_id):
    booking_id = ObjectId()

    first = acquire_guard(
        migration_db, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-05"
    )
    second = acquire_guard(
        migration_db, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-05"
    )

    assert first == second
    assert migration_db[GUARDS_COLLECTION].count_documents({}) == 1


def test_same_resource_with_different_dates_is_an_integrity_error(
    migration_db, listing_id
):
    booking_id = ObjectId()
    acquire_guard(
        migration_db, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-05"
    )

    with pytest.raises(GuardIntegrityError):
        acquire_guard(
            migration_db,
            listing_id,
            BOOKING,
            booking_id,
            "2026-11-04",
            "2026-11-06",
        )


def test_same_resource_on_another_listing_is_an_integrity_error(
    migration_db, listing_id
):
    booking_id = ObjectId()
    acquire_guard(
        migration_db, listing_id, BOOKING, booking_id, "2026-11-03", "2026-11-05"
    )

    with pytest.raises(GuardIntegrityError):
        acquire_guard(
            migration_db,
            ObjectId(),
            BOOKING,
            booking_id,
            "2026-11-03",
            "2026-11-05",
        )


def test_different_resources_cannot_claim_the_same_date(
    migration_db, listing_id
):
    first = ObjectId()
    second = ObjectId()
    acquire_guard(
        migration_db, listing_id, BOOKING, first, "2026-11-03", "2026-11-05"
    )

    with pytest.raises(AvailabilityConflict) as raised:
        acquire_guard(
            migration_db, listing_id, BOOKING, second, "2026-11-04", "2026-11-06"
        )

    assert raised.value.listing_id == listing_id
    assert raised.value.occupied_dates == ["2026-11-04", "2026-11-05"]
    assert migration_db[GUARDS_COLLECTION].count_documents({}) == 1


def test_adjacent_guards_are_allowed(migration_db, listing_id):
    acquire_guard(
        migration_db, listing_id, BOOKING, ObjectId(), "2026-11-03", "2026-11-05"
    )
    acquire_guard(
        migration_db, listing_id, BOOKING, ObjectId(), "2026-11-05", "2026-11-07"
    )

    assert migration_db[GUARDS_COLLECTION].count_documents({}) == 2


def test_different_listings_may_claim_the_same_dates(migration_db):
    acquire_guard(
        migration_db, ObjectId(), BOOKING, ObjectId(), "2026-11-03", "2026-11-05"
    )
    acquire_guard(
        migration_db, ObjectId(), BOOKING, ObjectId(), "2026-11-03", "2026-11-05"
    )

    assert migration_db[GUARDS_COLLECTION].count_documents({}) == 2


# Availability reads


def test_availability_includes_guards_and_deduplicates_sources(
    migration_db, listing_id
):
    confirmed = insert_booking(
        migration_db, listing_id, "2026-11-03", "2026-11-05"
    )
    acquire_guard(
        migration_db,
        listing_id,
        BOOKING,
        confirmed,
        "2026-11-03",
        "2026-11-05",
    )
    block = insert_block(migration_db, listing_id, "2026-11-10", "2026-11-12")
    acquire_guard(
        migration_db, listing_id, BLOCK, block, "2026-11-10", "2026-11-12"
    )
    pending = insert_booking(
        migration_db, listing_id, "2026-11-20", "2026-11-22", status="pending"
    )
    acquire_guard(
        migration_db,
        listing_id,
        BOOKING,
        pending,
        "2026-11-20",
        "2026-11-22",
    )

    ranges = unavailable_ranges(
        migration_db, listing_id, "2026-11-01", "2026-11-30"
    )

    assert [
        (item.start_date.isoformat(), item.end_date.isoformat(), item.status)
        for item in ranges
    ] == [
        ("2026-11-03", "2026-11-05", "confirmed"),
        ("2026-11-10", "2026-11-12", "blocked"),
        ("2026-11-20", "2026-11-22", "confirmed"),
    ]
    # Internal guard identifiers are not part of the public response.
    assert "booking:" not in str([item.model_dump() for item in ranges])


def test_availability_can_exclude_the_booking_being_confirmed(
    migration_db, listing_id
):
    own = insert_booking(
        migration_db, listing_id, "2026-11-03", "2026-11-05"
    )
    acquire_guard(
        migration_db,
        listing_id,
        BOOKING,
        own,
        "2026-11-03",
        "2026-11-05",
    )
    other = insert_booking(
        migration_db, listing_id, "2026-11-10", "2026-11-12"
    )
    acquire_guard(
        migration_db,
        listing_id,
        BOOKING,
        other,
        "2026-11-10",
        "2026-11-12",
    )
    block = insert_block(migration_db, listing_id, "2026-11-20", "2026-11-22")
    acquire_guard(
        migration_db, listing_id, BLOCK, block, "2026-11-20", "2026-11-22"
    )

    ranges = unavailable_ranges(
        migration_db,
        listing_id,
        "2026-11-01",
        "2026-11-30",
        exclude_booking_id=own,
    )

    assert [
        (item.start_date.isoformat(), item.end_date.isoformat(), item.status)
        for item in ranges
    ] == [
        ("2026-11-10", "2026-11-12", "confirmed"),
        ("2026-11-20", "2026-11-22", "blocked"),
    ]


def test_stale_guard_blocks_until_reconciled(migration_db, listing_id):
    cancelled = insert_booking(
        migration_db,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        status="cancelled",
    )
    acquire_guard(
        migration_db,
        listing_id,
        BOOKING,
        cancelled,
        "2026-11-03",
        "2026-11-05",
    )

    assert unavailable_ranges(
        migration_db, listing_id, "2026-11-01", "2026-11-10"
    )

    result = reconcile_stale_guards(migration_db, grace_seconds=0)

    assert result["removed"]
    assert not result["issues"]
    assert unavailable_ranges(
        migration_db, listing_id, "2026-11-01", "2026-11-10"
    ) == []


def test_reconcile_keeps_an_active_confirmed_guard(migration_db, listing_id):
    confirmed = insert_booking(
        migration_db, listing_id, "2026-11-03", "2026-11-05"
    )
    acquire_guard(
        migration_db,
        listing_id,
        BOOKING,
        confirmed,
        "2026-11-03",
        "2026-11-05",
    )

    result = reconcile_stale_guards(migration_db, grace_seconds=0)

    assert result["removed"] == []
    assert result["kept"] == 1
    assert migration_db[GUARDS_COLLECTION].count_documents({}) == 1


def test_reconcile_keeps_a_recent_guard(migration_db, listing_id):
    pending = insert_booking(
        migration_db,
        listing_id,
        "2026-11-03",
        "2026-11-05",
        status="pending",
    )
    acquire_guard(
        migration_db,
        listing_id,
        BOOKING,
        pending,
        "2026-11-03",
        "2026-11-05",
    )

    result = reconcile_stale_guards(migration_db, grace_seconds=300)

    assert result["removed"] == []
    assert result["kept"] == 1


def test_reconcile_reports_a_date_mismatch_and_keeps_the_guard(
    migration_db, listing_id
):
    confirmed = insert_booking(
        migration_db, listing_id, "2026-11-03", "2026-11-05"
    )
    identifier = f"booking:{confirmed}"
    migration_db[GUARDS_COLLECTION].insert_one(
        {
            "_id": identifier,
            "listing_id": listing_id,
            "resource_type": BOOKING,
            "resource_id": confirmed,
            "occupied_dates": ["2026-11-03", "2026-11-04", "2026-11-05"],
            "created_at": datetime.now(timezone.utc) - timedelta(days=1),
        }
    )

    result = reconcile_stale_guards(migration_db, grace_seconds=0)

    assert result["removed"] == []
    assert result["issues"]
    assert migration_db[GUARDS_COLLECTION].find_one({"_id": identifier})


# Backfill


def test_backfill_creates_guards_for_active_resources_only(migration_db):
    listing = ObjectId()
    confirmed = insert_booking(
        migration_db, listing, "2026-11-03", "2026-11-05"
    )
    pending = insert_booking(
        migration_db, listing, "2026-11-10", "2026-11-12", status="pending"
    )
    rejected = insert_booking(
        migration_db, listing, "2026-11-15", "2026-11-17", status="rejected"
    )
    cancelled = insert_booking(
        migration_db, listing, "2026-11-20", "2026-11-22", status="cancelled"
    )
    block = insert_block(migration_db, listing, "2026-12-01", "2026-12-03")

    result = backfill_availability_guards(migration_db)

    assert result["completed"] is True
    assert result["counts"]["confirmed_bookings"] == 1
    assert result["counts"]["manual_blocks"] == 1
    assert result["counts"]["guards_created"] == 2
    assert result["conflicts"] == []

    guard_ids = {
        document["_id"]
        for document in migration_db[GUARDS_COLLECTION].find({}, {"_id": 1})
    }
    assert guard_ids == {f"booking:{confirmed}", f"block:{block}"}
    for inactive in (pending, rejected, cancelled):
        assert f"booking:{inactive}" not in guard_ids
    assert guard_migration_complete(migration_db) is True
    require_guard_migration(migration_db)


def test_backfill_is_idempotent(migration_db):
    listing = ObjectId()
    insert_booking(migration_db, listing, "2026-11-03", "2026-11-05")
    insert_block(migration_db, listing, "2026-11-10", "2026-11-12")

    first = backfill_availability_guards(migration_db)
    second = backfill_availability_guards(migration_db)

    assert first["counts"]["guards_created"] == 2
    assert second["counts"]["guards_created"] == 0
    assert second["counts"]["guards_existing"] == 2
    assert second["completed"] is True
    assert migration_db[GUARDS_COLLECTION].count_documents({}) == 2


def test_backfill_reports_overlapping_legacy_bookings(migration_db):
    listing = ObjectId()
    first = insert_booking(
        migration_db, listing, "2026-11-03", "2026-11-06"
    )
    second = insert_booking(
        migration_db, listing, "2026-11-05", "2026-11-08"
    )

    result = backfill_availability_guards(migration_db)

    assert result["completed"] is False
    reported = {item["resource_id"] for item in result["conflicts"]}
    assert reported == {str(first), str(second)}
    assert all(item["listing_id"] == str(listing) for item in result["conflicts"])
    assert all(item["overlapping_dates"] for item in result["conflicts"])
    assert guard_migration_complete(migration_db) is False
    with pytest.raises(GuardMigrationIncomplete):
        require_guard_migration(migration_db)

    marker = migration_db[MIGRATION_MARKERS_COLLECTION].find_one(
        {"_id": MIGRATION_MARKER_ID}
    )
    assert marker["status"] == "incomplete"
    assert "completed_at" not in marker

    # The migration never deletes or changes either source record.
    assert migration_db.bookings.count_documents({"listing_id": listing}) == 2
    assert migration_db.bookings.count_documents(
        {"listing_id": listing, "status": "confirmed"}
    ) == 2


def test_backfill_reports_booking_and_block_overlap(migration_db):
    listing = ObjectId()
    booking = insert_booking(
        migration_db, listing, "2026-11-03", "2026-11-05"
    )
    block = insert_block(migration_db, listing, "2026-11-04", "2026-11-06")

    result = backfill_availability_guards(migration_db)

    assert result["completed"] is False
    reported = {
        (item["resource_type"], item["resource_id"])
        for item in result["conflicts"]
    }
    assert (BOOKING, str(booking)) in reported
    assert (BLOCK, str(block)) in reported


def test_backfill_recovers_after_a_conflict_is_resolved(migration_db):
    listing = ObjectId()
    first = insert_booking(
        migration_db, listing, "2026-11-03", "2026-11-06"
    )
    insert_booking(migration_db, listing, "2026-11-05", "2026-11-08")

    assert backfill_availability_guards(migration_db)["completed"] is False

    migration_db.bookings.update_one(
        {"_id": first}, {"$set": {"status": "cancelled"}}
    )
    release_guard(migration_db, BOOKING, first)
    result = backfill_availability_guards(migration_db)

    assert result["completed"] is True
    assert guard_migration_complete(migration_db) is True


def test_backfill_marks_an_empty_database_complete(migration_db):
    result = backfill_availability_guards(migration_db)

    assert result["completed"] is True
    assert result["conflicts"] == []
    assert guard_migration_complete(migration_db) is True


def test_backfill_reports_invalid_source_records(migration_db):
    migration_db.bookings.insert_one(
        {
            "_id": ObjectId(),
            "listing_id": "not-an-object-id",
            "status": "confirmed",
            "check_in": "2026-11-03",
            "check_out": "2026-11-05",
        }
    )

    result = backfill_availability_guards(migration_db)

    assert result["completed"] is False
    assert result["conflicts"][0]["reasons"] == [
        "source record has no valid listing_id"
    ]
    assert guard_migration_complete(migration_db) is False


# Readiness


def test_readiness_requires_the_unique_guard_index(migration_db):
    migration_db[MIGRATION_MARKERS_COLLECTION].insert_one(
        {"_id": MIGRATION_MARKER_ID, "status": "complete"}
    )

    # The fixture creates the index, so the migration is ready.
    require_guard_migration(migration_db)
    assert guard_index_ready(migration_db) is True

    migration_db[GUARDS_COLLECTION].drop_index(GUARD_INDEX_NAME)

    assert guard_index_ready(migration_db) is False
    with pytest.raises(GuardMigrationIncomplete):
        require_guard_migration(migration_db)
