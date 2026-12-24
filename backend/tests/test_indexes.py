from bson import ObjectId
import pytest
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.indexes import (
    BLOCKED_DATE_INDEXES,
    BOOKING_INDEXES,
    GUARD_INDEX_KEYS,
    GUARD_INDEX_NAME,
    ensure_indexes,
)


def _index_keys(index_information, name):
    return [tuple(pair) for pair in index_information[name]["key"]]


def test_ensure_indexes_creates_the_required_indexes(database):
    ensure_indexes(database)

    bookings = database.bookings.index_information()
    blocked_dates = database.blocked_dates.index_information()
    guards = database.availability_guards.index_information()

    for name, keys in BOOKING_INDEXES:
        assert name in bookings
        assert _index_keys(bookings, name) == list(keys)
        assert not bookings[name].get("unique")

    for name, keys in BLOCKED_DATE_INDEXES:
        assert name in blocked_dates
        assert _index_keys(blocked_dates, name) == list(keys)
        assert not blocked_dates[name].get("unique")

    assert GUARD_INDEX_NAME in guards
    assert _index_keys(guards, GUARD_INDEX_NAME) == list(GUARD_INDEX_KEYS)
    assert guards[GUARD_INDEX_NAME].get("unique") is True


def test_ensure_indexes_can_run_more_than_once(database):
    ensure_indexes(database)
    first_bookings = database.bookings.index_information()
    first_blocked_dates = database.blocked_dates.index_information()
    first_guards = database.availability_guards.index_information()

    ensure_indexes(database)

    assert database.bookings.index_information() == first_bookings
    assert database.blocked_dates.index_information() == first_blocked_dates
    assert database.availability_guards.index_information() == first_guards
    assert "_id_" in database.bookings.index_information()


def test_ensure_indexes_preserves_existing_data(database):
    booking_id = ObjectId()
    blocked_id = ObjectId()
    database.bookings.insert_one({"_id": booking_id, "marker": "index-test"})
    database.blocked_dates.insert_one(
        {"_id": blocked_id, "marker": "index-test"}
    )

    try:
        ensure_indexes(database)
        ensure_indexes(database)

        assert database.bookings.find_one({"_id": booking_id}) == {
            "_id": booking_id,
            "marker": "index-test",
        }
        assert database.blocked_dates.find_one({"_id": blocked_id}) == {
            "_id": blocked_id,
            "marker": "index-test",
        }
    finally:
        database.bookings.delete_one({"_id": booking_id})
        database.blocked_dates.delete_one({"_id": blocked_id})


def test_booking_collections_are_accessible(database):
    ensure_indexes(database)

    collection_names = database.list_collection_names()

    assert "bookings" in collection_names
    assert "blocked_dates" in collection_names


def test_application_startup_creates_the_indexes(client, database):
    response = client.get("/api/health")

    assert response.status_code == 200

    bookings = database.bookings.index_information()
    blocked_dates = database.blocked_dates.index_information()
    guards = database.availability_guards.index_information()

    for name, _keys in BOOKING_INDEXES:
        assert name in bookings
    for name, _keys in BLOCKED_DATE_INDEXES:
        assert name in blocked_dates
    assert GUARD_INDEX_NAME in guards
    assert guards[GUARD_INDEX_NAME].get("unique") is True


def test_guard_index_rejects_overlapping_claims(database):
    ensure_indexes(database)
    listing_id = ObjectId()
    first_id = ObjectId()
    second_id = ObjectId()
    adjacent_id = ObjectId()

    database.availability_guards.insert_one(
        {
            "_id": f"booking:{first_id}",
            "listing_id": listing_id,
            "resource_type": "booking",
            "resource_id": first_id,
            "occupied_dates": ["2026-11-10", "2026-11-11"],
        }
    )
    try:
        with pytest.raises(DuplicateKeyError):
            database.availability_guards.insert_one(
                {
                    "_id": f"booking:{second_id}",
                    "listing_id": listing_id,
                    "resource_type": "booking",
                    "resource_id": second_id,
                    "occupied_dates": ["2026-11-11", "2026-11-12"],
                }
            )

        # The shared boundary is not an occupied night for the first guard.
        database.availability_guards.insert_one(
            {
                "_id": f"booking:{adjacent_id}",
                "listing_id": listing_id,
                "resource_type": "booking",
                "resource_id": adjacent_id,
                "occupied_dates": ["2026-11-12", "2026-11-13"],
            }
        )
    finally:
        database.availability_guards.delete_many({"listing_id": listing_id})


def test_ensure_indexes_uses_the_application_database(client, database):
    ensure_indexes()

    assert (
        "bookings_guest_id_created_at"
        in database.bookings.index_information()
    )


def test_index_failures_do_not_break_startup(database, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise PyMongoError("no connection")

    monkeypatch.setattr(database.bookings, "create_index", unavailable)

    ensure_indexes(database)

    assert "blocked_dates_owner_id_created_at" in (
        database.blocked_dates.index_information()
    )
