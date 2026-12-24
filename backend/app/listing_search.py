"""Search the public listing catalog with text and explicit booking filters."""

import os
import re
from difflib import SequenceMatcher
from itertools import batched
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pymongo.database import Database

from .amenities import AMENITY_KEY_SET
from . import booking_dates
from .availability import unavailable_listing_ids
from .booking_dates import BookingDates, DateOnly

SEARCH_FIELDS = ("title", "location", "country", "category", "description")
CARD_FIELDS = {
    field: 1 for field in ("title", "location", "country", "category", "price",
                           "image.url", "images.url", "max_guests")
}
WORD_PATTERN = re.compile(r"\w+")
CONNECTING_WORDS = {"a", "an", "the", "in", "at", "with", "for"}


def search_words(text: str) -> list[str]:
    words = WORD_PATTERN.findall(text.casefold())
    return [word for word in words if word not in CONNECTING_WORDS] or words


def matches_words(content: str, words: list[str]) -> bool:
    tokens = set(WORD_PATTERN.findall(content))
    return all(
        word in content
        or (
            len(word) >= 4
            and any(
                word[0] == token[0]
                and abs(len(word) - len(token)) <= 1
                and SequenceMatcher(None, word, token).ratio() >= 0.8
                for token in tokens
            )
        )
        for word in words
    )


class ListingSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    offset: int = Field(default=0, ge=0)
    limit: int | None = Field(default=None, ge=1, le=100)
    category: str | None = Field(default=None, max_length=100)
    sort: Literal["ascending", "descending"] | None = None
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
            stay = BookingDates(check_in=self.check_in, check_out=self.check_out)
            if self.check_in < booking_dates.booking_today():
                raise ValueError("Choose dates from today onwards (India time).")
            if stay.total_nights > 366:
                raise ValueError("Request up to 366 nights at a time.")
        return self


def matching_listings(db: Database, filters: ListingSearch):
    match = {"archived": {"$ne": True}}
    if filters.category:
        match["category"] = filters.category
    if filters.destination:
        destination = re.escape(filters.destination)
        match["location"] = {
            "$regex": rf"(?:^|,)\s*{destination}\s*(?:,|$)",
            "$options": "i",
        }
    if filters.max_price is not None:
        match["price"] = {"$lte": filters.max_price}
    if filters.guests is not None:
        match["$or"] = [
            {"max_guests": {"$gte": filters.guests}},
            {"max_guests": None},
        ]
    if filters.amenity is not None:
        match[f"amenities.{filters.amenity}"] = True

    index = os.environ.get("LISTING_SEARCH_INDEX", "").strip()
    words = search_words(filters.q)
    if words and index:
        text = {"query": " ".join(words), "fuzzy": {"maxEdits": 1, "prefixLength": 1}}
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
        projection = {**CARD_FIELDS, "description": 1} if words else CARD_FIELDS
        documents = db.listings.find(match, projection)
        if filters.limit:
            documents = documents.sort("_id", 1)
            if not filters.q and not filters.sort and not filters.guests and not filters.check_in:
                yield from documents.skip(filters.offset).limit(filters.limit)
                return

    # Local databases can still search the catalog before an Atlas index is set up.
    local_words = words if not index else []
    if local_words:
        documents = (
            document for document in documents
            if matches_words(
                " ".join(str(document.get(field) or "") for field in SEARCH_FIELDS).casefold(),
                local_words,
            )
        )
    if filters.check_in is None:
        yield from documents
        return

    for batch in batched(documents, 500):
        unavailable = unavailable_listing_ids(
            db, [doc["_id"] for doc in batch], filters.check_in, filters.check_out
        )
        yield from (doc for doc in batch if doc["_id"] not in unavailable)
