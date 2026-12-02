import math
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from .blocked_dates import BlockedDateReason
from .booking_dates import (
    BlockedDateCreate,
    BookingDates,
    DateOnly,
    nights_between,
)
from .bookings import BookingStatus, Currency, PaymentStatus
from .images import MAX_LISTING_IMAGES

# The category list used by existing listing data.
CATEGORIES = (
    "Mountain Escape",
    "Lakefront Retreat",
    "Snowy Peaks",
    "Coastal Haven",
    "Woodland Hideaway",
    "Desert Sanctuary",
    "Rural Charm",
    "Urban Oasis",
    "Hill Station",
    "Heritage Homestay",
    "Houseboat",
)


def _check_category(value: str) -> str:
    if value not in CATEGORIES:
        raise ValueError(f"must be one of: {', '.join(CATEGORIES)}")
    return value


Category = Annotated[str, AfterValidator(_check_category)]


class GeoPoint(BaseModel):
    """GeoJSON Point in MongoDB's [longitude, latitude] order."""

    type: Literal["Point"]
    coordinates: list[float] = Field(min_length=2, max_length=2)

    @field_validator("coordinates")
    @classmethod
    def _validate_coordinates(cls, value: list[float]) -> list[float]:
        longitude, latitude = value
        if not (math.isfinite(longitude) and math.isfinite(latitude)):
            raise ValueError("coordinates must be finite numbers")
        if not -180 <= longitude <= 180:
            raise ValueError("longitude must be between -180 and 180")
        if not -90 <= latitude <= 90:
            raise ValueError("latitude must be between -90 and 90")
        return value


class ListingImage(BaseModel):
    """The image object stored on a listing (Cloudinary URL and public id)."""

    url: str = Field(min_length=1, max_length=2000)
    filename: str = Field(min_length=1, max_length=300)

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        if not (value.startswith("https://") or value.startswith("/")):
            raise ValueError("image url must start with https:// or /")
        return value


class ListingPhoto(ListingImage):
    """An ordered listing photo returned by the image management API.

    ``id`` is a stable, server-generated identifier used to delete or reorder a
    photo. ``filename`` remains the Cloudinary public id.
    """

    id: str = Field(min_length=1, max_length=100)


class ListingImagesResponse(BaseModel):
    images: list[ListingPhoto]
    image_url: str | None
    max_images: int


class ListingImageOrder(BaseModel):
    """The complete ordered set of image ids for a listing."""

    image_ids: list[str] = Field(min_length=1, max_length=MAX_LISTING_IMAGES)


class Amenities(BaseModel):
    """The complete 31-key amenity configuration for a listing.

    ``StrictBool`` rejects strings and numbers, and ``extra="forbid"`` rejects
    unknown keys, so malformed amenity data cannot silently become available.
    All keys are required because the host editor always submits the complete
    catalogue.
    """

    model_config = ConfigDict(extra="forbid")

    bath: StrictBool
    hair_dryer: StrictBool
    cleaning_products: StrictBool
    shampoo: StrictBool
    hot_water: StrictBool
    washing_machine: StrictBool
    dryer: StrictBool
    iron: StrictBool
    extra_pillows_blankets: StrictBool
    tv: StrictBool
    sound_system: StrictBool
    air_conditioning: StrictBool
    heating: StrictBool
    ceiling_fan: StrictBool
    wifi: StrictBool
    dedicated_workspace: StrictBool
    kitchen: StrictBool
    refrigerator: StrictBool
    microwave: StrictBool
    cooking_basics: StrictBool
    dining_table: StrictBool
    smoke_alarm: StrictBool
    carbon_monoxide_alarm: StrictBool
    fire_extinguisher: StrictBool
    first_aid_kit: StrictBool
    balcony: StrictBool
    patio: StrictBool
    garden: StrictBool
    outdoor_furniture: StrictBool
    free_parking: StrictBool
    swimming_pool: StrictBool


class Owner(BaseModel):
    id: str
    username: str


class ReviewAuthor(Owner):
    # Optional display name, used when an account has a friendlier name than
    # its login handle (for example, seeded demo reviewers).
    name: str | None = None


class ListingCard(BaseModel):
    id: str
    title: str | None
    price: int | float | None
    location: str | None
    country: str | None
    category: str | None
    image_url: str | None


class ListingDetail(ListingCard):
    description: str | None
    owner: Owner | None
    geometry: GeoPoint | None
    # Only meaningful alongside geometry. Imported catalogue pins are
    # locality-level, so the UI must not present them as exact addresses.
    location_precision: Literal["exact", "approximate"] | None = None
    images: list[ListingPhoto]
    amenities: dict[str, bool] | None = None
    # Capacity details are optional so listings created before these fields
    # existed still serialise. Missing values are never invented.
    max_guests: int | None = None
    bedrooms: int | None = None
    beds: int | None = None
    bathrooms: float | None = None


def _reject_bool_or_string(value):
    # Numeric strings and booleans must not be silently coerced into a number.
    if isinstance(value, bool) or isinstance(value, str):
        raise ValueError("must be a number")
    return value


# StrictInt rejects booleans, numeric strings, and fractional values, which is
# what the listing capacity contract requires. Bathrooms accept fractions but
# still reject booleans and strings.
MaxGuests = Annotated[StrictInt, Field(ge=1)]
Bedrooms = Annotated[StrictInt, Field(ge=0)]
Beds = Annotated[StrictInt, Field(ge=1)]
Bathrooms = Annotated[float, BeforeValidator(_reject_bool_or_string), Field(gt=0)]


class ListingCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=5000)
    price: int = Field(ge=0)
    location: str = Field(min_length=1, max_length=200)
    country: str = Field(min_length=1, max_length=100)
    category: Category
    # Existing clients send one ``image``. The multi-image form sends an
    # ordered ``images`` array instead. Both are accepted, and at least one
    # photo is required.
    image: ListingImage | None = None
    images: list[ListingImage] | None = Field(
        default=None, max_length=MAX_LISTING_IMAGES
    )
    amenities: Amenities | None = None
    geometry: GeoPoint | None = None
    # Optional at the API level for older clients; the host form requires them
    # for new listings. Omitted values are simply not stored.
    max_guests: MaxGuests | None = None
    bedrooms: Bedrooms | None = None
    beds: Beds | None = None
    bathrooms: Bathrooms | None = None

    @model_validator(mode="after")
    def _require_photo(self):
        if self.image is None and not self.images:
            raise ValueError("at least one photo is required")
        return self


class ListingUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=5000)
    price: int | None = Field(default=None, ge=0)
    location: str | None = Field(default=None, min_length=1, max_length=200)
    country: str | None = Field(default=None, min_length=1, max_length=100)
    category: Category | None = None
    image: ListingImage | None = None
    amenities: Amenities | None = None
    geometry: GeoPoint | None = None
    max_guests: MaxGuests | None = None
    bedrooms: Bedrooms | None = None
    beds: Beds | None = None
    bathrooms: Bathrooms | None = None


def _reject_bool(value):
    # Python treats True as 1; an explicit rating must be a real integer.
    if isinstance(value, bool):
        raise ValueError("rating must be an integer from 1 to 5")
    return value


# The review contract used by existing listing data: an integer rating and a
# non-empty comment. 2000 characters is a new API safety limit.
Rating = Annotated[int, BeforeValidator(_reject_bool), Field(ge=1, le=5)]


class ReviewCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    rating: Rating
    comment: str = Field(min_length=1, max_length=2000)


class ReviewUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    rating: Rating | None = None
    comment: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def _require_change(self):
        if self.rating is None and self.comment is None:
            raise ValueError("provide a rating or comment to update")
        return self


class ReviewPublic(BaseModel):
    id: str
    rating: int | None
    comment: str | None
    author: ReviewAuthor | None
    created_at: datetime | None


class DescriptionRequest(BaseModel):
    """Listing details used to generate or refine a description."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    location: str = Field(min_length=1, max_length=200)
    country: str | None = Field(default=None, max_length=100)
    category: Category
    details: str | None = Field(default=None, max_length=1000)


class DescriptionResponse(BaseModel):
    description: str


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=300)


class SearchFilters(BaseModel):
    """The only criteria the model may extract from a natural-language query."""

    location: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    min_price: float | None = None
    max_price: float | None = None


class SearchResponse(BaseModel):
    listings: list[ListingCard]
    filters: SearchFilters


class SignupRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    # No upper bounds here: existing users may have longer values.
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class AuthUser(BaseModel):
    id: str
    username: str
    email: str


class AvailabilityQuery(BaseModel):
    """Strict date-only query parameters for a listing availability request.

    The window uses the same half-open ``[start_date, end_date)`` convention as
    bookings and manual blocks.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    start_date: DateOnly
    end_date: DateOnly

    @model_validator(mode="after")
    def _validate_window(self):
        if nights_between(self.start_date, self.end_date) < 1:
            raise ValueError("end_date must be later than start_date")
        return self


class UnavailableRange(BaseModel):
    """A half-open unavailable range that is safe to expose publicly.

    ``status`` is ``confirmed`` for a confirmed booking and ``blocked`` for a
    manual host block. No guest, owner, payment or note fields are included.
    """

    start_date: date
    end_date: date
    status: Literal["confirmed", "blocked"]


class AvailabilityResponse(BaseModel):
    listing_id: str
    start_date: date
    end_date: date
    unavailable_ranges: list[UnavailableRange]


class AvailabilityCheck(BaseModel):
    available: bool
    conflicts: list[UnavailableRange]


class BookingCreateRequest(BaseModel):
    """Guest-supplied booking fields.

    Identity, ownership, price, totals and statuses are derived by the server.
    ``extra="forbid"`` rejects attempts to supply those fields.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    check_in: DateOnly
    check_out: DateOnly
    guests: MaxGuests
    # Guest profiles do not store a phone number, so the guest supplies it with
    # the request and the server snapshots it onto the booking.
    guest_phone: str = Field(min_length=1, max_length=30)
    guest_message: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _validate_stay(self):
        # Reuse the canonical stay validator rather than duplicating it.
        BookingDates(check_in=self.check_in, check_out=self.check_out)
        return self


class BookingPublic(BaseModel):
    """Booking details safe to return to the guest who owns the booking."""

    id: str
    listing_id: str
    listing_title: str | None
    listing_image_url: str | None
    check_in: date
    check_out: date
    total_nights: int
    guests: int
    price_per_night: int
    total_amount: int
    currency: Currency
    status: BookingStatus
    payment_status: PaymentStatus
    created_at: datetime


class HostListingSummary(BaseModel):
    """Lightweight property entry for the host dashboard selector.

    Deliberately excludes description, owner, geometry and review ids: the
    dashboard only needs enough to identify and price the property.
    """

    id: str
    title: str | None
    image_url: str | None
    location: str | None
    country: str | None
    price: int | float | None


class HostBooking(BaseModel):
    """A booking as shown to the host who owns its listing.

    Includes the guest contact snapshot because the host must be able to reply.
    It never includes authentication records or the guest's other bookings.
    """

    id: str
    listing_id: str
    check_in: date
    check_out: date
    total_nights: int
    guests: int
    guest_name: str | None
    guest_email: str | None
    guest_phone: str | None
    guest_message: str | None
    price_per_night: int
    total_amount: int
    currency: Currency
    status: BookingStatus
    payment_status: PaymentStatus
    created_at: datetime
    responded_at: datetime | None


class HostBlockedDate(BaseModel):
    """A manual host block, private to the host who created it."""

    id: str
    start_date: date
    end_date: date
    reason: str
    note: str | None
    created_at: datetime


class HostBlockedDateCreate(BlockedDateCreate):
    """Host-supplied manual block fields.

    Ownership, listing and timestamps are derived by the server, so
    ``extra="forbid"`` inherited from :class:`BlockedDateCreate` rejects any
    attempt to supply them.
    """

    reason: BlockedDateReason
    note: str | None = Field(default=None, max_length=1000)
