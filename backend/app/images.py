"""Cloudinary storage and listing photo normalization.

Listings may store a legacy single ``image`` or an ordered ``images`` array; the
array order is authoritative and index 0 is the cover. ``filename`` is the
Cloudinary public id.
"""

import hashlib
import logging

import cloudinary
import cloudinary.uploader
from cloudinary.exceptions import Error as CloudinaryError

from .config import cloudinary_config

logger = logging.getLogger(__name__)

CLOUDINARY_FOLDER = "airbnb_DEV"
# The formats accepted for listing image uploads.
ALLOWED_FORMATS = ["png", "jpg", "jpeg", "webp"]
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# A listing can show at most ten photos. The first photo is the cover.
MAX_LISTING_IMAGES = 10


class ImageStorageError(Exception):
    """Raised when the image provider cannot complete a request."""


def image_format(content: bytes) -> str | None:
    """Detect the image type from its signature instead of trusting the upload."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return None


def upload_image(content: bytes) -> dict:
    """Upload image bytes and return the fields stored on a listing."""
    credentials = cloudinary_config()
    if credentials is None:
        raise ImageStorageError("Cloudinary is not configured")

    try:
        cloudinary.config(secure=True, **credentials)
        result = cloudinary.uploader.upload(
            content,
            folder=CLOUDINARY_FOLDER,
            allowed_formats=ALLOWED_FORMATS,
            resource_type="image",
        )
    except CloudinaryError as exc:
        raise ImageStorageError("Image upload failed") from exc

    url = result.get("secure_url")
    public_id = result.get("public_id")
    if not isinstance(url, str) or not isinstance(public_id, str):
        raise ImageStorageError("Image upload returned an unexpected result")
    return {"url": url, "filename": public_id}


def is_cloudinary_image(image: object) -> bool:
    """Return True when a stored image is a Cloudinary asset we may delete.

    Seeded listings store an arbitrary ``filename`` even for Unsplash and
    local ``/images`` URLs, so the URL host is the only reliable signal.
    """
    if not isinstance(image, dict):
        return False
    url = image.get("url")
    filename = image.get("filename")
    return (
        isinstance(filename, str)
        and bool(filename)
        and isinstance(url, str)
        and url.startswith("https://res.cloudinary.com/")
    )


def delete_image(public_id: str) -> None:
    """Delete an image from Cloudinary. Raises ImageStorageError on failure."""
    credentials = cloudinary_config()
    if credentials is None:
        raise ImageStorageError("Cloudinary is not configured")

    try:
        cloudinary.config(secure=True, **credentials)
        cloudinary.uploader.destroy(public_id, invalidate=True)
    except CloudinaryError as exc:
        raise ImageStorageError("Image deletion failed") from exc
    logger.info("Deleted Cloudinary image %s", public_id)


def _photo_id(image: dict) -> str:
    """Return the stable API identifier for a stored image.

    New uploads already carry an id. Older records (including legacy single
    image documents) get a deterministic id derived from their stored Cloudinary
    identity so the same image is addressable across requests.
    """
    existing = image.get("id")
    if isinstance(existing, str) and existing:
        return existing
    key = f"{image.get('filename', '')}|{image.get('url', '')}"
    return "img_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def normalize_photo(image: object) -> dict | None:
    """Return a usable photo object, or None for malformed stored data.

    Extra stored metadata is preserved. The URL and Cloudinary public id are
    required for a photo to be addressable and safely deletable.
    """
    if not isinstance(image, dict):
        return None

    url = image.get("url")
    filename = image.get("filename")
    if not isinstance(url, str) or not url:
        return None
    if not isinstance(filename, str) or not filename:
        return None

    photo = dict(image)
    photo["url"] = url
    photo["filename"] = filename
    photo["id"] = _photo_id(photo)
    return photo


def array_images(document: object) -> list[dict]:
    """Return valid photos stored in the ordered ``images`` array only."""
    raw = document.get("images") if isinstance(document, dict) else None
    if not isinstance(raw, list):
        return []

    photos = []
    for item in raw:
        photo = normalize_photo(item)
        if photo is not None:
            photos.append(photo)
    return photos


def legacy_image(document: object) -> dict | None:
    """Return the old single-image field when it contains a usable photo."""
    image = document.get("image") if isinstance(document, dict) else None
    return normalize_photo(image)


def normalize_images(document: object) -> list[dict]:
    """Return the listing's photos in display order.

    A valid ``images`` array always wins. Only listings without usable array
    entries fall back to the legacy single ``image`` field, so the cover is
    never duplicated.
    """
    photos = array_images(document)
    if photos:
        return photos
    fallback = legacy_image(document)
    return [fallback] if fallback else []


def stored_images(document: object) -> list[dict]:
    """Return every photo referenced by either storage format.

    Used for cleanup when a listing is deleted or an image is replaced, where
    an older ``image`` field may still reference an asset alongside the array.
    """
    photos = array_images(document)
    fallback = legacy_image(document)
    if fallback is not None:
        identity = (fallback.get("filename"), fallback.get("url"))
        if all((photo.get("filename"), photo.get("url")) != identity for photo in photos):
            photos.append(fallback)
    return photos


def cover_image_url(document: object) -> str | None:
    """Return the first usable URL without requiring full photo metadata.

    Listing cards and booking responses only need the cover, so this accepts
    documents projected with just ``images.url`` or ``image.url``.
    """
    raw = document.get("images") if isinstance(document, dict) else None
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                url = item.get("url")
                if isinstance(url, str) and url:
                    return url

    image = document.get("image") if isinstance(document, dict) else None
    if isinstance(image, dict):
        url = image.get("url")
        if isinstance(url, str) and url:
            return url
    return None


def cover_image(photo: dict) -> dict:
    """Return the legacy cover object (without the API-only id)."""
    return {"url": photo["url"], "filename": photo["filename"]}
