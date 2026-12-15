"""Search the public listing catalog with text and explicit booking filters."""

import os
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pymongo.database import Database

from .amenities import AMENITY_KEY_SET
from .availability import check_availability
from .booking_dates import BookingDates, DateOnly

SEARCH_FIELDS = ("title", "location", "country", "category", "description")
CARD_FIELDS = {
    field: 1 for field in (*SEARCH_FIELDS, "price", "image", "images.url")
}


class ListingSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    q: str = Field(default="", max_length=160)
    destination: str | None = Field(default=None, max_length=160)
    max_price: Annotated[int, Field(ge=0)] | None = None
    guests: Annotated[int, Field(ge=1)] | None = None
    amenity: str | None = None
    check_in: DateOnly | None = None
    check_out: DateOnly | None = None

    @model_validator(mode="after")
    def validate_filters(self):
        if self.amenity is not None and self.amenity not in AMENITY_KEY_SET:
            raise ValueError("Choose a supported amenity.")
        if self.check_in is not None or self.check_out is not None:
            if self.check_in is None or self.check_out is None:
                raise ValueError("Enter both check-in and checkout dates.")
            BookingDates(check_in=self.check_in, check_out=self.check_out)
        return self


def matching_listings(db: Database, filters: ListingSearch):
    match = {}
    if filters.destination:
        destination = re.escape(filters.destination)
        match["location"] = {
            "$regex": rf"(?:^|,)\s*{destination}\s*(?:,|$)",
            "$options": "i",
        }
    if filters.max_price is not None:
        match["price"] = {"$lte": filters.max_price}
    if filters.guests is not None:
        match["max_guests"] = {"$gte": filters.guests}
    if filters.amenity is not None:
        match[f"amenities.{filters.amenity}"] = True

    index = os.environ.get("LISTING_SEARCH_INDEX", "").strip()
    if filters.q and index:
        text = {"query": filters.q, "fuzzy": {"maxEdits": 1, "prefixLength": 1}}
        documents = db.listings.aggregate([
            {"$search": {"index": index, "compound": {
                "must": [{"text": {
                    **text, "path": list(SEARCH_FIELDS), "matchCriteria": "all",
                }}],
                "should": [{"text": {
                    **text, "path": ["title", "location"],
                    "score": {"boost": {"value": 2}},
                }}],
            }}},
            {"$match": match},
            {"$project": CARD_FIELDS},
        ])
    else:
        documents = db.listings.find(match, CARD_FIELDS)

    # Local databases can still search the catalog before an Atlas index is set up.
    words = filters.q.casefold().split() if not index else []
    for document in documents:
        if words:
            content = " ".join(
                str(document.get(field) or "") for field in SEARCH_FIELDS
            ).casefold()
            if not all(word in content for word in words):
                continue
        if filters.check_in is None or check_availability(
            db, document["_id"], filters.check_in, filters.check_out
        ).available:
            yield document
