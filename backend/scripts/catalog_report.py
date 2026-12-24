"""Read-only checks for catalogue rollout. No provider calls or database writes."""

from itertools import batched
from time import perf_counter

from app import database, images
from app.availability_guards import guard_index_ready, guard_migration_complete
from app.listing_search import ListingSearch, matching_listings


def unverified_images(db):
    listings = db.listings.find({}, {"image": 1, "images": 1, "owner": 1})
    for batch in batched(listings, 50):
        photos = [
            (listing, photo)
            for listing in batch
            for photo in images.stored_images(listing)
            if images.is_cloudinary_image(photo)
        ]
        names = {photo["filename"] for _, photo in photos}
        if not names:
            continue
        verified = {
            (upload["_id"], upload.get("url"), upload.get("owner_id"))
            for upload in db.uploads.find({"_id": {"$in": list(names)}}, {"url": 1, "owner_id": 1})
        }
        for listing, photo in photos:
            key = (photo["filename"], photo["url"], listing.get("owner"))
            if not key[2] or key not in verified:
                yield str(listing["_id"]), photo["filename"]


def report(db):
    print("Unique night index ready", guard_index_ready(db))
    print("Guard migration complete", guard_migration_complete(db))
    print("Listings without capacity", db.listings.count_documents(
        {"archived": {"$ne": True}, "max_guests": None}
    ))
    for name in ("listings", "users", "reviews", "bookings", "blocked_dates", "availability_guards"):
        for index in db[name].list_indexes():
            print(name, index["name"], dict(index["key"]), "unique" if index.get("unique") else "")
    start = perf_counter()
    rows = list(matching_listings(db, ListingSearch(limit=25)))
    print("First page", len(rows), "records in", round((perf_counter() - start) * 1000, 1), "ms")
    for listing_id, filename in unverified_images(db):
        print("Verify provider ownership", listing_id, filename)


if __name__ == "__main__":
    database.connect()
    try:
        report(database.get_database())
    finally:
        database.close()
