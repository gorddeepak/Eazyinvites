"""Concurrency tests for the availability guards on a real loopback MongoDB."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from bson import ObjectId
from fastapi import HTTPException

from app.auth import hash_password
from app.availability_guards import GUARDS_COLLECTION
from app.host import accept_host_booking, create_host_blocked_date
from app.indexes import ensure_guard_index
from app.schemas import HostBlockedDateCreate

PASSWORD = "ConcurrencyPassword123!"


def unique(prefix):
    return f"{prefix}_{uuid4().hex[:10]}"


def create_user(database):
    username = unique("concurrent")
    salt, password_hash = hash_password(PASSWORD)
    result = database.users.insert_one(
        {
            "username": username,
            "email": f"{username}@example.com",
            "salt": salt,
            "hash": password_hash,
            "__v": 0,
        }
    )
    return {
        "_id": result.inserted_id,
        "id": str(result.inserted_id),
        "username": username,
        "email": f"{username}@example.com",
    }


def create_listing(database, owner_id):
    result = database.listings.insert_one(
        {
            "title": "Concurrency Test Stay",
            "description": "A listing used by concurrency tests.",
            "image": {"url": "/images/concurrency.png", "filename": "race"},
            "price": 4500,
            "location": "Varkala",
            "country": "India",
            "geometry": {"type": "Point", "coordinates": [76.7, 8.7]},
            "category": "Coastal Haven",
            "owner": owner_id,
            "review": [],
            "__v": 0,
        }
    )
    return result.inserted_id


def nights(check_in, check_out):
    return (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days


def insert_booking(database, listing_id, check_in, check_out, status="pending"):
    created_at = datetime.now(timezone.utc)
    result = database.bookings.insert_one(
        {
            "listing_id": listing_id,
            "owner_id": ObjectId(),
            "guest_id": ObjectId(),
            "guest": {
                "name": "Race Guest",
                "email": "race@example.com",
                "phone": "+91 90000 00000",
                "message": "Race test.",
            },
            "check_in": check_in,
            "check_out": check_out,
            "total_nights": nights(check_in, check_out),
            "guests": 2,
            "price_per_night": 2000,
            "total_amount": 2000 * nights(check_in, check_out),
            "currency": "INR",
            "status": status,
            "payment_status": "paid",
            "created_at": created_at,
            "updated_at": created_at,
            "responded_at": None,
            "cancelled_at": None,
        }
    )
    return result.inserted_id


@pytest.fixture
def race_setup(database):
    host = create_user(database)
    listing_id = create_listing(database, host["_id"])
    ensure_guard_index(database)

    yield database, host, listing_id

    database.bookings.delete_many({"listing_id": listing_id})
    database.blocked_dates.delete_many({"listing_id": listing_id})
    database.availability_guards.delete_many({"listing_id": listing_id})
    database.listings.delete_one({"_id": listing_id})
    database.users.delete_one({"_id": host["_id"]})


def run_together(callables):
    """Run each zero-argument callable after a shared barrier release."""
    barrier = threading.Barrier(len(callables))

    def wrap(callable_):
        barrier.wait(timeout=10)
        try:
            return ("ok", callable_())
        except HTTPException as exc:
            return ("http_error", exc.status_code)
        except Exception as exc:  # pragma: no cover - surfaced by assertions
            return ("error", repr(exc))

    with ThreadPoolExecutor(max_workers=len(callables)) as executor:
        futures = [executor.submit(wrap, callable_) for callable_ in callables]
        return [future.result(timeout=30) for future in futures]


def accept(database, host, listing_id, booking_id):
    def call():
        return accept_host_booking(
            str(listing_id),
            str(booking_id),
            user=host,
            db=database,
            _=None,
        )

    return call


def create_block(database, host, listing_id, start_date, end_date):
    payload = HostBlockedDateCreate(
        start_date=start_date,
        end_date=end_date,
        reason="maintenance",
        note="Concurrency test block",
    )

    def call():
        return create_host_blocked_date(
            str(listing_id),
            payload,
            user=host,
            db=database,
            _=None,
        )

    return call


def statuses(database, booking_ids):
    return {
        str(document["_id"]): document["status"]
        for document in database.bookings.find(
            {"_id": {"$in": booking_ids}}, {"status": 1}
        )
    }


def guard_count(database, listing_id):
    return database[GUARDS_COLLECTION].count_documents({"listing_id": listing_id})


# Test A: two accepts of the same booking


def test_a_concurrent_accepts_of_the_same_booking_are_idempotent(race_setup):
    database, host, listing_id = race_setup
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06"
    )

    results = run_together(
        [
            accept(database, host, listing_id, booking_id),
            accept(database, host, listing_id, booking_id),
        ]
    )

    assert [result[0] for result in results] == ["ok", "ok"], results
    assert statuses(database, [booking_id]) == {str(booking_id): "confirmed"}
    assert guard_count(database, listing_id) == 1


# Test B: two overlapping pending bookings


def test_b_concurrent_accepts_of_overlapping_bookings_pick_one_winner(race_setup):
    database, host, listing_id = race_setup
    first = insert_booking(database, listing_id, "2026-11-03", "2026-11-06")
    second = insert_booking(database, listing_id, "2026-11-05", "2026-11-08")

    results = run_together(
        [
            accept(database, host, listing_id, first),
            accept(database, host, listing_id, second),
        ]
    )

    successes = [result for result in results if result[0] == "ok"]
    conflicts = [
        result
        for result in results
        if result[0] == "http_error" and result[1] == 409
    ]
    assert len(successes) == 1
    assert len(conflicts) == 1

    final = statuses(database, [first, second])
    assert sorted(final.values()) == ["confirmed", "rejected"]
    # Exactly one overlapping reservation holds a guard.
    assert guard_count(database, listing_id) == 1


# Test C: accept versus manual block


def test_c_concurrent_accept_and_block_cannot_claim_the_same_night(race_setup):
    database, host, listing_id = race_setup
    booking_id = insert_booking(
        database, listing_id, "2026-11-03", "2026-11-06"
    )

    results = run_together(
        [
            accept(database, host, listing_id, booking_id),
            create_block(database, host, listing_id, "2026-11-05", "2026-11-08"),
        ]
    )

    successes = [result for result in results if result[0] == "ok"]
    conflicts = [
        result
        for result in results
        if result[0] == "http_error" and result[1] == 409
    ]
    assert len(successes) == 1
    assert len(conflicts) == 1

    final_status = statuses(database, [booking_id])[str(booking_id)]
    blocks = database.blocked_dates.count_documents({"listing_id": listing_id})
    assert (final_status, blocks) in {
        ("confirmed", 0),
        ("pending", 1),
    }
    # Whichever request won, only one guard exists for the contested nights.
    assert guard_count(database, listing_id) == 1


# Test D: two adjacent pending bookings


def test_d_concurrent_accepts_of_adjacent_bookings_both_succeed(race_setup):
    database, host, listing_id = race_setup
    first = insert_booking(database, listing_id, "2026-11-03", "2026-11-05")
    second = insert_booking(database, listing_id, "2026-11-05", "2026-11-07")

    results = run_together(
        [
            accept(database, host, listing_id, first),
            accept(database, host, listing_id, second),
        ]
    )

    assert [result[0] for result in results] == ["ok", "ok"]
    assert statuses(database, [first, second]) == {
        str(first): "confirmed",
        str(second): "confirmed",
    }
    assert guard_count(database, listing_id) == 2
