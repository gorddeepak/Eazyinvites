"""Listing photo management tests."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from conftest import register_upload
from bson import ObjectId
from pymongo.errors import PyMongoError

from app import images
from app.auth import hash_password
from app.database import get_database
from app.main import app

ORIGIN = "http://localhost:5173"
PASSWORD = "PhotoPassword123!"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"phase7-image"
WEBP_BYTES = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"phase7-image"


def unique(prefix):
    return f"{prefix}_{uuid4().hex[:10]}"


def create_user(database, username=None):
    username = username or unique("photo_owner")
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
    return {"_id": result.inserted_id, "id": str(result.inserted_id), "username": username}


def login(client, user):
    response = client.post(
        "/api/auth/login",
        json={"username": user["username"], "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text


def cloudinary_photo(index):
    return {
        "url": f"https://res.cloudinary.com/demo/image/upload/photo{index}.jpg",
        "filename": f"airbnb_DEV/photo{index}",
    }


def listing_payload(photos=None, **overrides):
    payload = {
        "title": "Photo Cabin",
        "description": "A cabin with several photos.",
        "price": 2500,
        "location": "Manali",
        "country": "India",
        "category": "Mountain Escape",
        "images": photos or [cloudinary_photo(1)],
        "geometry": {"type": "Point", "coordinates": [77.18, 32.24]},
    }
    payload.update(overrides)
    return payload


def create_listing(client, photos=None, **overrides):
    payload = listing_payload(photos, **overrides)
    for photo in payload["images"]:
        register_upload(client, photo)
    response = client.post(
        "/api/listings",
        json=payload,
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()


def insert_listing(database, owner, **fields):
    document = {
        "title": "Inserted Stay",
        "description": "Inserted directly for legacy coverage.",
        "price": 1200,
        "location": "Varkala",
        "country": "India",
        "category": "Coastal Haven",
        "owner": owner["_id"],
        "review": [],
        "__v": 0,
        **fields,
    }
    result = database.listings.insert_one(document)
    return result.inserted_id


@pytest.fixture
def make_user(database):
    created = []

    def _make():
        user = create_user(database)
        created.append(user["_id"])
        return user

    yield _make

    database.listings.delete_many({"owner": {"$in": created}})
    database.users.delete_many({"_id": {"$in": created}})


@pytest.fixture
def fake_upload(monkeypatch):
    uploads = []

    def _upload(content):
        uploads.append(content)
        photo = cloudinary_photo(len(uploads) + 100)
        return dict(photo)

    monkeypatch.setattr(images, "upload_image", _upload)
    return uploads


def upload_photo(client, listing_id, content=PNG_BYTES, filename="photo.png"):
    return client.post(
        f"/api/listings/{listing_id}/images",
        files={"file": (filename, content, "image/png")},
        headers={"Origin": ORIGIN},
    )


def test_create_listing_stores_ordered_photos_and_cover(client, database, make_user):
    login(client, make_user())

    created = create_listing(
        client, [cloudinary_photo(1), cloudinary_photo(2), cloudinary_photo(3)]
    )

    assert [photo["url"] for photo in created["images"]] == [
        cloudinary_photo(1)["url"],
        cloudinary_photo(2)["url"],
        cloudinary_photo(3)["url"],
    ]
    assert all(photo["id"] for photo in created["images"])
    assert created["image_url"] == cloudinary_photo(1)["url"]

    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert [photo["filename"] for photo in stored["images"]] == [
        "airbnb_DEV/photo1",
        "airbnb_DEV/photo2",
        "airbnb_DEV/photo3",
    ]
    assert stored["image"] == cloudinary_photo(1)


def test_create_listing_rejects_more_than_ten_photos(client, make_user):
    login(client, make_user())

    response = client.post(
        "/api/listings",
        json=listing_payload([cloudinary_photo(index) for index in range(11)]),
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 422


def test_upload_appends_photo_and_keeps_cover(client, database, make_user, fake_upload):
    login(client, make_user())
    created = create_listing(client, [cloudinary_photo(1)])

    response = upload_photo(client, created["id"])

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["max_images"] == 10
    assert len(body["images"]) == 2
    assert body["images"][0]["url"] == cloudinary_photo(1)["url"]
    assert body["images"][1]["url"] == cloudinary_photo(101)["url"]
    assert body["image_url"] == cloudinary_photo(1)["url"]
    assert fake_upload == [PNG_BYTES]

    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert len(stored["images"]) == 2
    assert stored["image"] == cloudinary_photo(1)


def test_upload_accepts_webp(client, make_user, fake_upload):
    login(client, make_user())
    created = create_listing(client)

    response = upload_photo(client, created["id"], WEBP_BYTES, "photo.webp")

    assert response.status_code == 201, response.text
    assert fake_upload == [WEBP_BYTES]


def test_upload_rejects_invalid_type_and_size(client, make_user, fake_upload, monkeypatch):
    login(client, make_user())
    created = create_listing(client)

    disguised = upload_photo(client, created["id"], b"not an image")
    monkeypatch.setattr(images, "MAX_IMAGE_BYTES", len(PNG_BYTES) - 1)
    oversized = upload_photo(client, created["id"])

    assert disguised.status_code == 422
    assert oversized.status_code == 413
    assert fake_upload == []


def test_upload_enforces_ten_photo_limit_before_uploading(
    client, database, make_user, fake_upload
):
    login(client, make_user())
    created = create_listing(
        client, [cloudinary_photo(index) for index in range(10)]
    )

    response = upload_photo(client, created["id"])

    assert response.status_code == 409
    assert response.json() == {"detail": "A listing can have at most 10 photos"}
    assert fake_upload == []
    assert len(database.listings.find_one({"_id": ObjectId(created["id"])})["images"]) == 10


def test_upload_provider_failure_leaves_listing_unchanged(
    client, database, make_user, monkeypatch
):
    login(client, make_user())
    created = create_listing(client)

    def failing_upload(_content):
        raise images.ImageStorageError("provider down")

    monkeypatch.setattr(images, "upload_image", failing_upload)
    response = upload_photo(client, created["id"])

    assert response.status_code == 503
    assert response.json() == {"detail": "Image storage is unavailable"}
    assert len(database.listings.find_one({"_id": ObjectId(created["id"])})["images"]) == 1


def test_upload_cleans_up_asset_when_database_update_fails(
    client, database, make_user, fake_upload, monkeypatch
):
    login(client, make_user())
    created = create_listing(client)
    deleted = []
    monkeypatch.setattr(images, "delete_image", deleted.append)

    class FailingCollection:
        def __init__(self, collection):
            self._collection = collection

        def update_one(self, *_args, **_kwargs):
            raise PyMongoError("update failed")

        def __getattr__(self, name):
            return getattr(self._collection, name)

    class FailingListingsDatabase:
        def __init__(self, db):
            self.listings = FailingCollection(db.listings)

        def __getattr__(self, name):
            return getattr(database, name)

    app.dependency_overrides[get_database] = lambda: FailingListingsDatabase(database)
    try:
        response = upload_photo(client, created["id"])
    finally:
        app.dependency_overrides.pop(get_database, None)

    assert response.status_code == 503
    assert deleted == ["airbnb_DEV/photo101"]
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert len(stored["images"]) == 1


def test_upload_requires_auth_origin_and_ownership(client, database, make_user, fake_upload):
    owner = make_user()
    intruder = make_user()
    login(client, owner)
    created = create_listing(client)
    client.cookies.clear()

    anonymous = upload_photo(client, created["id"])

    login(client, intruder)
    forbidden = upload_photo(client, created["id"])
    bad_origin = client.post(
        f"/api/listings/{created['id']}/images",
        files={"file": ("photo.png", PNG_BYTES, "image/png")},
        headers={"Origin": "https://evil.example"},
    )

    assert anonymous.status_code == 401
    assert forbidden.status_code == 404
    assert bad_origin.status_code == 403
    assert fake_upload == []


def test_delete_uses_stored_public_id_and_updates_cover(
    client, database, make_user, monkeypatch
):
    deleted = []
    monkeypatch.setattr(images, "delete_image", deleted.append)
    login(client, make_user())
    created = create_listing(
        client, [cloudinary_photo(1), cloudinary_photo(2), cloudinary_photo(3)]
    )
    middle = created["images"][1]

    response = client.delete(
        f"/api/listings/{created['id']}/images/{middle['id']}",
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [photo["url"] for photo in body["images"]] == [
        cloudinary_photo(1)["url"],
        cloudinary_photo(3)["url"],
    ]
    assert body["image_url"] == cloudinary_photo(1)["url"]
    assert deleted == [middle["filename"]]

    cover = body["images"][0]
    removed_cover = client.delete(
        f"/api/listings/{created['id']}/images/{cover['id']}",
        headers={"Origin": ORIGIN},
    )
    assert removed_cover.status_code == 200
    assert removed_cover.json()["image_url"] == cloudinary_photo(3)["url"]
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["image"] == cloudinary_photo(3)


def test_delete_cloudinary_failure_keeps_listing_usable(
    client, database, make_user, monkeypatch
):
    login(client, make_user())
    created = create_listing(client, [cloudinary_photo(1), cloudinary_photo(2)])
    target = created["images"][1]

    def failing_delete(_public_id):
        raise images.ImageStorageError("provider down")

    monkeypatch.setattr(images, "delete_image", failing_delete)
    response = client.delete(
        f"/api/listings/{created['id']}/images/{target['id']}",
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200
    assert [photo["url"] for photo in response.json()["images"]] == [
        cloudinary_photo(1)["url"]
    ]
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert [photo["filename"] for photo in stored["images"]] == ["airbnb_DEV/photo1"]


def test_delete_rejects_image_from_another_listing(
    client, database, make_user, monkeypatch
):
    deleted = []
    monkeypatch.setattr(images, "delete_image", deleted.append)
    login(client, make_user())
    first = create_listing(client, [cloudinary_photo(1)])
    second = create_listing(client, [cloudinary_photo(2)], title="Second")

    response = client.delete(
        f"/api/listings/{first['id']}/images/{second['images'][0]['id']}",
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 404
    assert deleted == []
    assert len(database.listings.find_one({"_id": ObjectId(first["id"])})["images"]) == 1
    assert len(database.listings.find_one({"_id": ObjectId(second["id"])})["images"]) == 1


def test_shared_asset_is_not_deleted_while_another_listing_uses_it(
    client, database, make_user, monkeypatch
):
    deleted = []
    monkeypatch.setattr(images, "delete_image", deleted.append)
    login(client, make_user())
    shared = cloudinary_photo(1)
    first = create_listing(client, [shared], title="First")
    second = create_listing(client, [shared], title="Second")

    response = client.delete(
        f"/api/listings/{first['id']}/images/{first['images'][0]['id']}",
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200
    assert deleted == []
    assert len(database.listings.find_one({"_id": ObjectId(second["id"])})["images"]) == 1


def test_reorder_sets_cover_and_preserves_metadata(client, database, make_user):
    login(client, make_user())
    created = create_listing(
        client, [cloudinary_photo(1), cloudinary_photo(2), cloudinary_photo(3)]
    )
    ids = [photo["id"] for photo in created["images"]]

    response = client.patch(
        f"/api/listings/{created['id']}/images",
        json={"image_ids": [ids[2], ids[0], ids[1]]},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [photo["url"] for photo in body["images"]] == [
        cloudinary_photo(3)["url"],
        cloudinary_photo(1)["url"],
        cloudinary_photo(2)["url"],
    ]
    assert body["image_url"] == cloudinary_photo(3)["url"]
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["image"] == cloudinary_photo(3)

    retry = client.patch(
        f"/api/listings/{created['id']}/images",
        json={"image_ids": [ids[2], ids[0], ids[1]]},
        headers={"Origin": ORIGIN},
    )
    assert retry.status_code == 200
    assert retry.json() == body


def test_reorder_rejects_duplicate_missing_and_foreign_ids(client, make_user):
    login(client, make_user())
    first = create_listing(client, [cloudinary_photo(1), cloudinary_photo(2)])
    second = create_listing(client, [cloudinary_photo(3)], title="Second")
    ids = [photo["id"] for photo in first["images"]]

    duplicate = client.patch(
        f"/api/listings/{first['id']}/images",
        json={"image_ids": [ids[0], ids[0]]},
        headers={"Origin": ORIGIN},
    )
    missing = client.patch(
        f"/api/listings/{first['id']}/images",
        json={"image_ids": [ids[0]]},
        headers={"Origin": ORIGIN},
    )
    foreign = client.patch(
        f"/api/listings/{first['id']}/images",
        json={"image_ids": [ids[0], second["images"][0]["id"]]},
        headers={"Origin": ORIGIN},
    )

    assert duplicate.status_code == 400
    assert missing.status_code == 400
    assert foreign.status_code == 400


def test_image_management_requires_ownership(client, database, make_user, monkeypatch):
    deleted = []
    monkeypatch.setattr(images, "delete_image", deleted.append)
    owner = make_user()
    intruder = make_user()
    login(client, owner)
    created = create_listing(client, [cloudinary_photo(1), cloudinary_photo(2)])
    ids = [photo["id"] for photo in created["images"]]
    client.cookies.clear()

    login(client, intruder)
    upload = upload_photo(client, created["id"])
    remove = client.delete(
        f"/api/listings/{created['id']}/images/{ids[0]}",
        headers={"Origin": ORIGIN},
    )
    reorder = client.patch(
        f"/api/listings/{created['id']}/images",
        json={"image_ids": [ids[1], ids[0]]},
        headers={"Origin": ORIGIN},
    )

    assert [response.status_code for response in (upload, remove, reorder)] == [404, 404, 404]
    assert deleted == []
    assert len(database.listings.find_one({"_id": ObjectId(created["id"])})["images"]) == 2


def test_legacy_single_image_is_returned_and_preserved_on_upload(
    client, database, make_user, fake_upload
):
    user = make_user()
    login(client, user)
    legacy = {
        "url": "https://res.cloudinary.com/demo/image/upload/legacy.jpg",
        "filename": "airbnb_DEV/legacy",
    }
    listing_id = insert_listing(database, user, image=legacy)

    detail = client.get(f"/api/listings/{listing_id}")
    assert detail.status_code == 200
    assert detail.json()["image_url"] == legacy["url"]
    assert detail.json()["images"] == [
        {
            "url": legacy["url"],
            "filename": legacy["filename"],
            "id": detail.json()["images"][0]["id"],
        }
    ]
    assert detail.json()["images"][0]["id"]

    response = upload_photo(client, str(listing_id))

    assert response.status_code == 201, response.text
    body = response.json()
    assert [photo["url"] for photo in body["images"]] == [
        legacy["url"],
        cloudinary_photo(101)["url"],
    ]
    assert body["image_url"] == legacy["url"]
    stored = database.listings.find_one({"_id": listing_id})
    assert [photo["filename"] for photo in stored["images"]] == [
        "airbnb_DEV/legacy",
        "airbnb_DEV/photo101",
    ]
    assert stored["image"] == legacy


def test_legacy_cover_can_be_removed_through_new_endpoint(
    client, database, make_user, monkeypatch
):
    deleted = []
    monkeypatch.setattr(images, "delete_image", deleted.append)
    user = make_user()
    login(client, user)
    legacy = {
        "url": "https://res.cloudinary.com/demo/image/upload/legacy.jpg",
        "filename": "airbnb_DEV/legacy",
    }
    listing_id = insert_listing(database, user, image=legacy)
    detail = client.get(f"/api/listings/{listing_id}").json()

    response = client.delete(
        f"/api/listings/{listing_id}/images/{detail['images'][0]['id']}",
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200
    assert response.json()["images"] == []
    assert deleted == []  # No verified upload for legacy data.
    stored = database.listings.find_one({"_id": listing_id})
    assert "image" not in stored
    assert stored["images"] == []


def test_listing_without_photos_returns_empty_images(client, database, make_user):
    user = make_user()
    login(client, user)
    listing_id = insert_listing(database, user)

    detail = client.get(f"/api/listings/{listing_id}")

    assert detail.status_code == 200
    assert detail.json()["images"] == []
    assert detail.json()["image_url"] is None


def test_legacy_edit_without_photo_changes_keeps_existing_cover(
    client, database, make_user
):
    user = make_user()
    login(client, user)
    legacy = {
        "url": "https://res.cloudinary.com/demo/image/upload/legacy.jpg",
        "filename": "airbnb_DEV/legacy",
    }
    listing_id = insert_listing(database, user, image=legacy)

    response = client.patch(
        f"/api/listings/{listing_id}",
        json={"title": "Renamed Legacy"},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200
    assert response.json()["image_url"] == legacy["url"]
    assert response.json()["images"][0]["url"] == legacy["url"]


def test_concurrent_uploads_cannot_exceed_the_limit(
    client, database, make_user, monkeypatch
):
    login(client, make_user())
    created = create_listing(
        client, [cloudinary_photo(index) for index in range(9)]
    )
    counter = {"value": 200}

    def fake_upload(_content):
        counter["value"] += 1
        return cloudinary_photo(counter["value"])

    monkeypatch.setattr(images, "upload_image", fake_upload)
    monkeypatch.setattr(images, "delete_image", lambda _public_id: None)

    def upload(_index):
        return upload_photo(client, created["id"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(upload, range(2)))

    statuses = sorted(response.status_code for response in responses)
    assert statuses == [201, 409]
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert len(stored["images"]) == 10


def test_cleanup_skips_recent_and_attached_uploads(database, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from scripts.cleanup_uploads import cleanup

    now = datetime.now(timezone.utc)
    owner = ObjectId()
    deleted = []
    monkeypatch.setattr(images, "delete_image", deleted.append)
    for index, age in [(701, 0), (702, 2), (703, 2)]:
        photo = cloudinary_photo(index)
        database.uploads.insert_one({
            "_id": photo["filename"], "url": photo["url"], "owner_id": owner,
            "created_at": now - timedelta(days=age),
        })
    listing = database.listings.insert_one({"images": [cloudinary_photo(703)]})
    try:
        assert cleanup(database) == 0
        assert deleted == []
        assert cleanup(database, apply=True) == 0
        assert deleted == [cloudinary_photo(702)["filename"]]
        assert database.uploads.count_documents({"owner_id": owner}) == 2
    finally:
        database.listings.delete_one({"_id": listing.inserted_id})


def test_catalog_report_does_not_claim_legacy_assets(database):
    from scripts.catalog_report import unverified_images

    photo = cloudinary_photo(808)
    owner = ObjectId()
    lid = database.listings.insert_one({"owner": owner, "image": photo}).inserted_id
    pair = (str(lid), photo["filename"])
    try:
        assert pair in set(unverified_images(database))
        assert database.uploads.find_one({"_id": photo["filename"]}) is None
        database.uploads.insert_one({"_id": photo["filename"], "url": photo["url"], "owner_id": owner})
        assert pair not in set(unverified_images(database))
    finally:
        database.listings.delete_one({"_id": lid})
