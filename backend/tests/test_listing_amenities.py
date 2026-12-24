from uuid import uuid4

import pytest
from bson import ObjectId

from app.amenities import AMENITY_KEYS
from app.auth import hash_password
from app.schemas import Amenities

ORIGIN = "http://localhost:5173"
PASSWORD = "AmenityPassword123!"


def unique(prefix):
    return f"{prefix}_{uuid4().hex[:10]}"


def create_user(database, username=None):
    username = username or unique("owner")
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
    }


def login(client, user):
    response = client.post(
        "/api/auth/login",
        json={"username": user["username"], "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text


def amenities_payload(**overrides):
    values = {key: False for key in AMENITY_KEYS}
    values.update(overrides)
    return values


def listing_payload(**overrides):
    payload = {
        "title": "Amenity Cabin",
        "description": "A quiet cabin with test amenities.",
        "price": 2500,
        "location": "Manali",
        "country": "India",
        "category": "Mountain Escape",
        "image": {"url": "/images/manali.png", "filename": "listingimage"},
        "geometry": {"type": "Point", "coordinates": [77.18, 32.24]},
    }
    payload.update(overrides)
    return payload


def post_listing(client, **overrides):
    return client.post(
        "/api/listings",
        json=listing_payload(**overrides),
        headers={"Origin": ORIGIN},
    )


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


def test_amenity_catalogue_is_exactly_31_unique_keys():
    assert len(AMENITY_KEYS) == 31
    assert len(set(AMENITY_KEYS)) == 31
    # The strict schema must expose the same keys in the same order.
    assert tuple(Amenities.model_fields) == AMENITY_KEYS


def test_create_listing_persists_selected_amenities(client, database, make_user):
    login(client, make_user())
    values = amenities_payload(wifi=True, kitchen=True, swimming_pool=False)

    response = post_listing(client, amenities=values)

    assert response.status_code == 201, response.text
    assert response.json()["amenities"] == values
    stored = database.listings.find_one({"_id": ObjectId(response.json()["id"])})
    assert stored["amenities"] == values
    assert set(stored["amenities"]) == set(AMENITY_KEYS)


def test_create_listing_accepts_all_false_amenities(client, database, make_user):
    login(client, make_user())
    values = amenities_payload()

    response = post_listing(client, amenities=values)

    assert response.status_code == 201, response.text
    assert response.json()["amenities"] == values
    stored = database.listings.find_one({"_id": ObjectId(response.json()["id"])})
    assert stored["amenities"] == values


def test_create_listing_defaults_amenities_when_omitted(client, database, make_user):
    login(client, make_user())

    response = post_listing(client)

    assert response.status_code == 201, response.text
    expected = amenities_payload()
    assert response.json()["amenities"] == expected
    stored = database.listings.find_one({"_id": ObjectId(response.json()["id"])})
    assert stored["amenities"] == expected


def test_create_listing_rejects_unknown_amenity_key(client, database, make_user):
    login(client, make_user())
    values = amenities_payload()
    values["hot_tub"] = True

    response = post_listing(client, amenities=values)

    assert response.status_code == 422, response.text
    assert database.listings.count_documents({"title": "Amenity Cabin"}) == 0


def test_create_listing_rejects_invalid_amenity_values(client, database, make_user):
    login(client, make_user())

    for invalid in ("true", "yes", 1, 0, None):
        values = amenities_payload()
        values["wifi"] = invalid
        response = post_listing(client, amenities=values)
        assert response.status_code == 422, f"{invalid!r}: {response.text}"

    assert database.listings.count_documents({"title": "Amenity Cabin"}) == 0


def test_create_listing_rejects_incomplete_amenities(client, database, make_user):
    login(client, make_user())
    values = amenities_payload()
    del values["wifi"]

    response = post_listing(client, amenities=values)

    assert response.status_code == 422, response.text
    assert database.listings.count_documents({"title": "Amenity Cabin"}) == 0


def test_create_listing_rejects_non_object_amenities(client, database, make_user):
    login(client, make_user())

    response = post_listing(client, amenities=["wifi"])

    assert response.status_code == 422, response.text
    assert database.listings.count_documents({"title": "Amenity Cabin"}) == 0


def test_update_listing_persists_amenities_and_preserves_other_fields(
    client, database, make_user
):
    login(client, make_user())
    created = post_listing(client).json()
    values = amenities_payload(wifi=True, air_conditioning=True, tv=False)

    response = client.patch(
        f"/api/listings/{created['id']}",
        json={"amenities": values},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["amenities"] == values
    assert updated["title"] == created["title"]
    assert updated["description"] == created["description"]
    assert updated["price"] == created["price"]
    assert updated["image_url"] == created["image_url"]
    assert updated["images"] == created["images"]
    assert updated["geometry"] == created["geometry"]

    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["amenities"] == values


def test_update_without_amenities_preserves_existing_values(
    client, database, make_user
):
    login(client, make_user())
    values = amenities_payload(wifi=True, kitchen=True)
    created = post_listing(client, amenities=values).json()

    response = client.patch(
        f"/api/listings/{created['id']}",
        json={"title": "Renamed Cabin"},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200, response.text
    assert response.json()["amenities"] == values
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["amenities"] == values


def test_update_amenities_does_not_overwrite_images(client, database, make_user):
    login(client, make_user())
    created = post_listing(
        client,
        image=None,
        images=[
            {"url": "/images/one.png", "filename": "one"},
            {"url": "/images/two.png", "filename": "two"},
        ],
    ).json()
    original_images = created["images"]
    original_cover = created["image_url"]

    response = client.patch(
        f"/api/listings/{created['id']}",
        json={"amenities": amenities_payload(wifi=True)},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["images"] == original_images
    assert updated["image_url"] == original_cover
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["images"] == original_images
    assert stored["image"]["url"] == original_cover


def test_image_reorder_does_not_overwrite_amenities(client, database, make_user):
    login(client, make_user())
    values = amenities_payload(wifi=True, hot_water=True)
    created = post_listing(
        client,
        image=None,
        images=[
            {"url": "/images/one.png", "filename": "one"},
            {"url": "/images/two.png", "filename": "two"},
        ],
        amenities=values,
    ).json()
    reversed_ids = [image["id"] for image in reversed(created["images"])]

    reordered = client.patch(
        f"/api/listings/{created['id']}/images",
        json={"image_ids": reversed_ids},
        headers={"Origin": ORIGIN},
    )

    assert reordered.status_code == 200, reordered.text
    assert reordered.json()["images"] == list(reversed(created["images"]))
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["amenities"] == values

    detail = client.get(f"/api/listings/{created['id']}").json()
    assert detail["amenities"] == values


def test_public_listing_returns_configured_amenities(client, make_user):
    login(client, make_user())
    values = amenities_payload(
        wifi=True,
        kitchen=True,
        smoke_alarm=True,
        swimming_pool=False,
        garden=False,
    )
    created = post_listing(client, amenities=values).json()

    response = client.get(f"/api/listings/{created['id']}")

    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["amenities"] == values
    assert detail["amenities"]["wifi"] is True
    assert detail["amenities"]["swimming_pool"] is False


def test_list_cards_keep_their_existing_contract(client, make_user):
    login(client, make_user())
    created = post_listing(client, amenities=amenities_payload(wifi=True)).json()

    response = client.get("/api/listings")

    assert response.status_code == 200
    card = next(item for item in response.json() if item["id"] == created["id"])
    assert "amenities" not in card
    assert set(card) == {
        "id",
        "title",
        "price",
        "location",
        "country",
        "category",
        "image_url",
        "max_guests",
    }


def test_legacy_listing_without_amenities_stays_unconfigured(
    client, database, make_user
):
    user = make_user()
    inserted = database.listings.insert_one(
        {
            "title": "Legacy Stay",
            "description": "Created before amenities existed.",
            "price": 1800,
            "location": "Varkala",
            "country": "India",
            "category": "Coastal Haven",
            "owner": user["_id"],
            "image": {"url": "/images/legacy.png", "filename": "legacy"},
            "review": [],
            "__v": 0,
        }
    )
    listing_id = str(inserted.inserted_id)

    detail = client.get(f"/api/listings/{listing_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["amenities"] is None

    login(client, user)
    unrelated = client.patch(
        f"/api/listings/{listing_id}",
        json={"title": "Legacy Stay Renamed"},
        headers={"Origin": ORIGIN},
    )
    assert unrelated.status_code == 200, unrelated.text
    assert unrelated.json()["amenities"] is None

    stored = database.listings.find_one({"_id": inserted.inserted_id})
    assert "amenities" not in stored

    values = amenities_payload(wifi=True, garden=True)
    configured = client.patch(
        f"/api/listings/{listing_id}",
        json={"amenities": values},
        headers={"Origin": ORIGIN},
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["amenities"] == values
    stored = database.listings.find_one({"_id": inserted.inserted_id})
    assert stored["amenities"] == values


def test_host_cannot_update_another_users_amenities(client, database, make_user):
    owner = make_user()
    intruder = make_user()
    login(client, owner)
    values = amenities_payload(wifi=True)
    created = post_listing(client, amenities=values).json()
    client.cookies.clear()

    login(client, intruder)
    response = client.patch(
        f"/api/listings/{created['id']}",
        json={"amenities": amenities_payload(wifi=False, tv=True)},
        headers={"Origin": ORIGIN},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Listing not found"}
    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["amenities"] == values


def test_update_rejects_invalid_amenities_without_changing_stored_data(
    client, database, make_user
):
    login(client, make_user())
    values = amenities_payload(wifi=True)
    created = post_listing(client, amenities=values).json()

    unknown = amenities_payload()
    unknown["hot_tub"] = True
    unknown_response = client.patch(
        f"/api/listings/{created['id']}",
        json={"amenities": unknown},
        headers={"Origin": ORIGIN},
    )
    assert unknown_response.status_code == 422, unknown_response.text

    invalid = amenities_payload()
    invalid["wifi"] = "yes"
    invalid_response = client.patch(
        f"/api/listings/{created['id']}",
        json={"amenities": invalid},
        headers={"Origin": ORIGIN},
    )
    assert invalid_response.status_code == 422, invalid_response.text

    stored = database.listings.find_one({"_id": ObjectId(created["id"])})
    assert stored["amenities"] == values
