import logging
from typing import Annotated
from uuid import uuid4

from bson import ObjectId
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pymongo.database import Database
from pymongo.errors import PyMongoError

from . import amenities, geocoding, images
from .auth import get_current_user, require_trusted_origin
from .database import get_database
from .schemas import (
    GeoPoint,
    ListingCard,
    ListingCreate,
    ListingDetail,
    ListingImageOrder,
    ListingImagesResponse,
    ListingUpdate,
    Owner,
)
from .listing_search import ListingSearch, matching_listings
from .uploads import read_validated_image

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/listings", tags=["listings"])

MAX_LISTING_IMAGES = images.MAX_LISTING_IMAGES


def _image_url(document: dict) -> str | None:
    return images.cover_image_url(document)


def _card_fields(document: dict) -> dict:
    return {
        "id": str(document["_id"]),
        "title": document.get("title"),
        "price": document.get("price"),
        "location": document.get("location"),
        "country": document.get("country"),
        "category": document.get("category"),
        "image_url": _image_url(document),
        "max_guests": document.get("max_guests"),
    }


def _owner(db: Database, owner_id) -> Owner | None:
    # Only the username is public; never return email, salt, or hash.
    if not isinstance(owner_id, ObjectId):
        return None

    user = db.users.find_one({"_id": owner_id}, {"username": 1})
    username = user.get("username") if user else None
    if not isinstance(username, str):
        return None

    return Owner(id=str(user["_id"]), username=username)


def _geometry(document: dict) -> dict | None:
    """Return stored geometry only when it is a usable GeoJSON Point."""
    geometry = document.get("geometry")
    if not isinstance(geometry, dict):
        return None
    try:
        return GeoPoint.model_validate(geometry).model_dump()
    except ValueError:
        # Malformed legacy geometry must not break the whole listing response.
        return None


def _detail_fields(db: Database, document: dict) -> dict:
    detail = _card_fields(document)
    detail["description"] = document.get("description")
    detail["owner"] = _owner(db, document.get("owner"))
    detail["geometry"] = _geometry(document)
    if detail["geometry"] is not None and document.get("location_precision") in (
        "exact",
        "approximate",
    ):
        detail["location_precision"] = document["location_precision"]
    detail["images"] = images.normalize_images(document)
    detail["amenities"] = amenities.stored_amenities(document)
    # Only expose capacity values that were actually stored. Legacy listings
    # keep ``None`` so the response and the guest page do not invent numbers.
    for field in ("bedrooms", "beds", "bathrooms"):
        detail[field] = document.get(field)
    return detail


def _detail_or_503(db: Database, document: dict) -> dict:
    try:
        return _detail_fields(db, document)
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


def owned_listing(db: Database, listing_id: str, user: dict) -> dict:
    """Return a listing owned by the authenticated user, or reject the request.

    Shared by the listing management routes and the host dashboard. Another
    user's listing is reported as missing so the API does not reveal it.
    """
    if not ObjectId.is_valid(listing_id):
        raise HTTPException(status_code=400, detail="Invalid listing id")

    try:
        document = db.listings.find_one({"_id": ObjectId(listing_id)})
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    # Another user's listing is reported as missing so the API does not reveal
    # it. The owner comparison uses the stored ObjectId, never client input.
    if document is None or document.get("owner") != user["_id"]:
        raise HTTPException(status_code=404, detail="Listing not found")
    return document


def _geocode_location(location: str) -> dict:
    try:
        return geocoding.geocode(location)
    except geocoding.LocationNotFound as exc:
        raise HTTPException(
            status_code=422,
            detail="Location could not be found. Check the location and try again.",
        ) from exc
    except geocoding.GeocodingUnavailable as exc:
        raise HTTPException(
            status_code=503, detail="Location service is unavailable"
        ) from exc


def _delete_image_if_unused(db: Database, image: object) -> None:
    """Delete a Cloudinary asset only when no listing still references it.

    MongoDB and Cloudinary are not one transaction, so cleanup is best effort
    and never breaks an otherwise successful request.
    """
    if not images.is_cloudinary_image(image):
        return
    public_id = image["filename"]
    try:
        referenced = db.listings.count_documents(
            {
                "$or": [
                    {"image.filename": public_id},
                    {"images.filename": public_id},
                ]
            }
        )
        if referenced > 0:
            return
        images.delete_image(public_id)
    except (PyMongoError, images.ImageStorageError):
        logger.warning("Could not delete unused image %s", public_id)


def _cleanup_images(db: Database, document: dict) -> None:
    """Best-effort cleanup for every asset referenced by a listing."""
    seen = set()
    for image in images.stored_images(document):
        public_id = image.get("filename")
        if public_id in seen:
            continue
        seen.add(public_id)
        _delete_image_if_unused(db, image)


def _photo_from_upload(stored: dict) -> dict:
    return {
        "url": stored["url"],
        "filename": stored["filename"],
        "id": uuid4().hex,
    }


def _photos_from_payload(payload: ListingCreate) -> list[dict]:
    """Combine the legacy image and ordered images into one photo list."""
    candidates = []
    if payload.image is not None:
        candidates.append(payload.image.model_dump())
    for image in payload.images or []:
        candidates.append(image.model_dump())

    photos = []
    seen = set()
    for candidate in candidates:
        identity = (candidate["url"], candidate["filename"])
        if identity in seen:
            continue
        seen.add(identity)
        photos.append({**candidate, "id": uuid4().hex})

    if len(photos) > MAX_LISTING_IMAGES:
        raise HTTPException(
            status_code=400,
            detail=f"A listing can have at most {MAX_LISTING_IMAGES} photos",
        )
    return photos


def _materialize_images(db: Database, document: dict) -> tuple[dict, list[dict]]:
    """Persist legacy single-image data into the ordered images array.

    Only writes when the normalized representation differs from what is
    stored, and only if the stored value has not changed underneath us. The
    caller always receives the freshest document and photo list.
    """
    photos = images.normalize_images(document)
    if not photos:
        return document, []

    stored = document.get("images")
    if stored == photos:
        return document, photos

    selector = {"_id": document["_id"]}
    if stored is None:
        selector["images"] = {"$exists": False}
    else:
        selector["images"] = stored

    try:
        db.listings.update_one(selector, {"$set": {"images": photos}})
        latest = db.listings.find_one({"_id": document["_id"]})
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    latest = latest or document
    return latest, images.normalize_images(latest)


def _images_response(document: dict) -> dict:
    photos = images.normalize_images(document)
    return {
        "images": photos,
        "image_url": photos[0]["url"] if photos else _image_url(document),
        "max_images": MAX_LISTING_IMAGES,
    }


def _cover(photo: dict) -> dict:
    return images.cover_image(photo)


def _listing_images_update(photos: list[dict]) -> dict:
    """Build a MongoDB update that also keeps the legacy cover field in sync."""
    update = {"$set": {"images": photos}}
    if photos:
        update["$set"]["image"] = _cover(photos[0])
    else:
        update["$unset"] = {"image": ""}
    return update


@router.get("", response_model=list[ListingCard])
def list_listings(db: Database = Depends(get_database)):
    try:
        # The existing browse page uses natural order with client-side category
        # filtering, so no server-side filtering or pagination is needed here.
        return [_card_fields(document) for document in db.listings.find({})]
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@router.get("/search", response_model=list[ListingCard])
def search_listings(
    filters: Annotated[ListingSearch, Query()],
    db: Database = Depends(get_database),
):
    try:
        cards = [_card_fields(document) for document in matching_listings(db, filters)]
        if filters.guests is not None:
            cards.sort(key=lambda card: card["max_guests"] is None)
        return cards
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Search is temporarily unavailable") from exc


# Declared before /{listing_id} so "mine" is not parsed as a listing id.
@router.get("/mine", response_model=list[ListingDetail])
def list_my_listings(
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
):
    try:
        documents = db.listings.find({"owner": user["_id"]})
        return [_detail_fields(db, document) for document in documents]
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@router.get("/{listing_id}", response_model=ListingDetail)
def get_listing(listing_id: str, db: Database = Depends(get_database)):
    if not ObjectId.is_valid(listing_id):
        raise HTTPException(status_code=400, detail="Invalid listing id")

    try:
        document = db.listings.find_one({"_id": ObjectId(listing_id)})
        if document is None:
            raise HTTPException(status_code=404, detail="Listing not found")

        return _detail_fields(db, document)
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@router.post("", response_model=ListingDetail, status_code=201)
def create_listing(
    payload: ListingCreate,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    # Ownership always comes from the verified session; any owner field in the
    # request body is ignored because the schema does not accept one.
    photos = _photos_from_payload(payload)
    # Older clients may omit the optional capacity fields. ``exclude_none``
    # keeps them out of the document instead of storing explicit nulls.
    document = payload.model_dump(
        exclude={"image", "images"}, exclude_none=True
    )
    document["images"] = photos
    document["image"] = _cover(photos[0])
    # A new listing is explicitly configured by its host. When an older client
    # omits the field, store the canonical all-false object so the listing is
    # never mistaken for one that has no amenity data at all.
    document["amenities"] = (
        payload.amenities.model_dump()
        if payload.amenities is not None
        else amenities.default_amenities()
    )
    document["owner"] = user["_id"]
    document["review"] = []
    document["__v"] = 0

    if document.get("geometry") is None:
        document["geometry"] = _geocode_location(payload.location)
        # The server geocodes free text, so the pin is a locality/address
        # match rather than a host-confirmed property point.
        document["location_precision"] = "approximate"

    try:
        result = db.listings.insert_one(document)
    except PyMongoError as exc:
        for photo in photos:
            _delete_image_if_unused(db, photo)
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    return _detail_or_503(db, {"_id": result.inserted_id, **document})


@router.patch("/{listing_id}", response_model=ListingDetail)
def update_listing(
    listing_id: str,
    payload: ListingUpdate,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    existing = owned_listing(db, listing_id, user)

    updates = payload.model_dump(
        exclude_unset=True, exclude={"geometry", "image"}, exclude_none=True
    )

    new_image = payload.image.model_dump() if payload.image is not None else None
    old_photos = images.normalize_images(existing)
    old_cover = old_photos[0] if old_photos else None
    if new_image is not None:
        new_photo = {**new_image, "id": uuid4().hex}
        # Replacing the cover keeps any other gallery photos in place.
        photos = [new_photo] + old_photos[1:]
        updates["images"] = photos
        updates["image"] = _cover(new_photo)

    if payload.location is not None and payload.location != existing.get("location"):
        # Only re-geocode when the free-text location actually changed, so an
        # unrelated edit cannot drop or replace valid existing geometry.
        updates["geometry"] = _geocode_location(payload.location)
        updates["location_precision"] = "approximate"
    elif payload.geometry is not None:
        updates["geometry"] = payload.geometry.model_dump()

    if updates:
        try:
            db.listings.update_one({"_id": existing["_id"]}, {"$set": updates})
        except PyMongoError as exc:
            if new_image is not None:
                _delete_image_if_unused(db, new_image)
            raise HTTPException(status_code=503, detail="Database unavailable") from exc

        if new_image is not None and old_cover != new_image:
            _delete_image_if_unused(db, old_cover)

    return _detail_or_503(db, {**existing, **updates})


@router.post(
    "/{listing_id}/images",
    response_model=ListingImagesResponse,
    status_code=201,
)
def upload_listing_photo(
    listing_id: str,
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Upload one photo and append it to the listing's ordered images array."""
    existing = owned_listing(db, listing_id, user)
    existing, current = _materialize_images(db, existing)

    if len(current) >= MAX_LISTING_IMAGES:
        raise HTTPException(
            status_code=409,
            detail=f"A listing can have at most {MAX_LISTING_IMAGES} photos",
        )

    content = read_validated_image(file)
    try:
        stored = images.upload_image(content)
    except images.ImageStorageError as exc:
        raise HTTPException(
            status_code=503, detail="Image storage is unavailable"
        ) from exc

    photo = _photo_from_upload(stored)
    try:
        # The size condition is evaluated by MongoDB in the same atomic update,
        # so two concurrent uploads cannot both take the last slot.
        result = db.listings.update_one(
            {
                "_id": existing["_id"],
                "$expr": {
                    "$lt": [
                        {"$size": {"$ifNull": ["$images", []]}},
                        MAX_LISTING_IMAGES,
                    ]
                },
            },
            [
                {
                    "$set": {
                        "images": {
                            "$concatArrays": [
                                {"$ifNull": ["$images", []]},
                                [{"$literal": photo}],
                            ]
                        }
                    }
                },
                {
                    "$set": {
                        "image": {
                            "url": {"$arrayElemAt": ["$images.url", 0]},
                            "filename": {"$arrayElemAt": ["$images.filename", 0]},
                        }
                    }
                },
            ],
        )
    except PyMongoError as exc:
        _delete_image_if_unused(db, stored)
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.modified_count == 0:
        # Capacity was filled by a concurrent request after the check above.
        _delete_image_if_unused(db, stored)
        raise HTTPException(
            status_code=409,
            detail=f"A listing can have at most {MAX_LISTING_IMAGES} photos",
        )

    updated = db.listings.find_one({"_id": existing["_id"]})
    return _images_response(updated or {**existing, "images": current + [photo]})


@router.delete(
    "/{listing_id}/images/{image_id}",
    response_model=ListingImagesResponse,
)
def delete_listing_photo(
    listing_id: str,
    image_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Remove a photo reference, then delete the stored Cloudinary asset."""
    existing = owned_listing(db, listing_id, user)
    existing, current = _materialize_images(db, existing)

    target = next((photo for photo in current if photo["id"] == image_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Image not found")

    remaining = [photo for photo in current if photo["id"] != image_id]
    try:
        # The exact current array makes a concurrent edit a stale request
        # rather than silently deleting a different photo.
        result = db.listings.update_one(
            {"_id": existing["_id"], "images": current},
            _listing_images_update(remaining),
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.modified_count == 0:
        raise HTTPException(
            status_code=409, detail="The photos changed. Refresh and try again."
        )

    _delete_image_if_unused(db, target)
    updated = db.listings.find_one({"_id": existing["_id"]})
    return _images_response(updated or {**existing, "images": remaining})


@router.patch(
    "/{listing_id}/images",
    response_model=ListingImagesResponse,
)
def reorder_listing_photos(
    listing_id: str,
    payload: ListingImageOrder,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Set the ordered image ids. Index 0 becomes the cover image."""
    existing = owned_listing(db, listing_id, user)
    existing, current = _materialize_images(db, existing)

    image_ids = payload.image_ids
    if len(image_ids) != len(set(image_ids)):
        raise HTTPException(status_code=400, detail="Image ids must be unique")
    if len(image_ids) != len(current):
        raise HTTPException(
            status_code=400, detail="Provide every listing image exactly once"
        )

    by_id = {photo["id"]: photo for photo in current}
    if set(image_ids) != set(by_id):
        raise HTTPException(
            status_code=400, detail="An image does not belong to this listing"
        )

    ordered = [by_id[image_id] for image_id in image_ids]
    try:
        result = db.listings.update_one(
            {"_id": existing["_id"], "images": current},
            _listing_images_update(ordered),
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.modified_count == 0:
        raise HTTPException(
            status_code=409, detail="The photos changed. Refresh and try again."
        )

    updated = db.listings.find_one({"_id": existing["_id"]})
    return _images_response(updated or {**existing, "images": ordered})


@router.delete("/{listing_id}/image")
def delete_listing_image(
    listing_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    """Legacy single-image endpoint: remove the current cover photo."""
    existing = owned_listing(db, listing_id, user)
    existing, current = _materialize_images(db, existing)

    if not current:
        return {"ok": True}

    removed = current[0]
    remaining = current[1:]
    try:
        result = db.listings.update_one(
            {"_id": existing["_id"], "images": current},
            _listing_images_update(remaining),
        )
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if result.modified_count == 0:
        raise HTTPException(
            status_code=409, detail="The photos changed. Refresh and try again."
        )

    _delete_image_if_unused(db, removed)
    return {"ok": True}


@router.delete("/{listing_id}")
def delete_listing(
    listing_id: str,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _: None = Depends(require_trusted_origin),
):
    existing = owned_listing(db, listing_id, user)
    # Deleting a listing also removes the reviews it references.
    review_ids = [
        review_id
        for review_id in existing.get("review") or []
        if isinstance(review_id, ObjectId)
    ]

    try:
        db.listings.delete_one({"_id": existing["_id"]})
        if review_ids:
            db.reviews.delete_many({"_id": {"$in": review_ids}})
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    _cleanup_images(db, existing)
    return {"ok": True}
