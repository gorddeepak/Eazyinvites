import logging
from datetime import datetime, timezone

from pymongo.database import Database
from pymongo.errors import PyMongoError
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from . import images
from .auth import get_current_user, require_trusted_origin
from .database import get_database
from .schemas import ListingImage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/uploads", tags=["uploads"])


def read_validated_image(file: UploadFile) -> bytes:
    """Read an uploaded image, enforcing the shared type and size limits."""
    content = file.file.read(images.MAX_IMAGE_BYTES + 1)
    if len(content) > images.MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image must be 5 MB or smaller")
    if images.image_format(content) is None:
        raise HTTPException(
            status_code=422, detail="Only PNG, JPEG and WebP images are supported"
        )
    return content


def store_upload(db: Database, user: dict, content: bytes) -> dict:
    photo = images.upload_image(content)
    # Only provider responses may establish ownership of a remote asset.
    db.uploads.insert_one({
        "_id": photo["filename"],
        "url": photo["url"],
        "owner_id": user["_id"],
        "created_at": datetime.now(timezone.utc),
    })
    return photo


def require_owned_upload(db: Database, user: dict, photo: dict) -> None:
    if images.is_cloudinary_image(photo) and not db.uploads.find_one(
        {"_id": photo["filename"], "url": photo["url"], "owner_id": user["_id"]}
    ):
        raise HTTPException(status_code=422, detail="Please upload this photo again.")


def image_in_use(db: Database, public_id: str) -> bool:
    return db.listings.find_one(
        {"$or": [{"image.filename": public_id}, {"images.filename": public_id}]},
        {"_id": 1},
    ) is not None


def delete_image_if_unused(db: Database, image: object, owner_id) -> bool:
    """Keep the upload record for a retry if provider cleanup fails."""
    if not images.is_cloudinary_image(image):
        return False
    public_id = image["filename"]
    asset = {"_id": public_id, "owner_id": owner_id, "url": image["url"]}
    try:
        if not db.uploads.find_one(asset) or image_in_use(db, public_id):
            return False
        images.delete_image(public_id)
        db.uploads.delete_one(asset)
        return True
    except (PyMongoError, images.ImageStorageError):
        logger.warning("Could not delete unused image %s", public_id)
        return False


@router.post("", response_model=ListingImage)
def upload_listing_image(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_database),
    _origin: None = Depends(require_trusted_origin),
):
    """Store one listing image and return the fields saved on the listing."""
    content = read_validated_image(file)

    try:
        return store_upload(db, user, content)
    except images.ImageStorageError as exc:
        raise HTTPException(status_code=502, detail="Image upload failed") from exc
