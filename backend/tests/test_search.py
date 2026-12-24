from bson import ObjectId

from app.availability_guards import BOOKING, acquire_guard


def test_search_checks_all_three_sources_and_preserves_checkout(client, database):
    ids = [ObjectId() for _ in range(6)]
    database.listings.insert_many([{"_id": lid, "location": "Batch Town"} for lid in ids])
    scope = {"listing_id": {"$in": ids}}
    try:
        for i, status in [(0, "confirmed"), (1, "pending")]:
            database.bookings.insert_one(dict(
                listing_id=ids[i], check_in="2026-11-01", check_out="2026-11-03", status=status
            ))
        database.blocked_dates.insert_one(dict(
            listing_id=ids[2], start_date="2026-11-03", end_date="2026-11-05"
        ))
        acquire_guard(database, ids[3], BOOKING, ObjectId(), "2026-11-02", "2026-11-03")
        acquire_guard(database, ids[4], BOOKING, ObjectId(), "2026-11-04", "2026-11-05")
        params = dict(destination="Batch Town", check_in="2026-11-02", check_out="2026-11-04")
        response = client.get("/api/listings/search", params=params)
        assert {doc["id"] for doc in response.json()} == {str(ids[i]) for i in [1, 4, 5]}
        params["check_in"] = "2026-09-29"
        assert client.get("/api/listings/search", params=params).status_code == 422
    finally:
        for collection in (database.bookings, database.blocked_dates, database.availability_guards):
            collection.delete_many(scope)
        database.listings.delete_many({"_id": {"$in": ids}})


def test_catalog_pages_and_global_sort(client, database):
    ids = database.listings.insert_many([
        {"category": "Page test", "price": price} for price in (50, 10, 30, None)
    ]).inserted_ids
    try:
        url = "/api/listings/search"
        params = dict(category="Page test", limit=2, offset=2)
        assert [x["id"] for x in client.get(url, params=params).json()] == list(map(str, ids[2:]))
        params["sort"] = "ascending"
        assert [x["price"] for x in client.get(url, params=params).json()] == [50, None]
        assert len(client.get("/api/listings?limit=1").json()) == 1
        assert client.get(url + "?limit=0").status_code == 422
    finally:
        database.listings.delete_many({"_id": {"$in": ids}})
