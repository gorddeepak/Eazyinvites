"""Canonical listing amenity catalogue and storage helpers.

Keep the keys synchronized with ``frontend/src/amenities.js``. A missing
``amenities`` field means the host never configured them, so it must not be
rendered as thirty-one unavailable facilities.
"""

# (key, display name, category)
AMENITY_CATALOG = (
    ("bath", "Bath", "Bathroom"),
    ("hair_dryer", "Hair dryer", "Bathroom"),
    ("cleaning_products", "Cleaning products", "Bathroom"),
    ("shampoo", "Shampoo", "Bathroom"),
    ("hot_water", "Hot water", "Bathroom"),
    ("washing_machine", "Washing machine", "Bedroom & laundry"),
    ("dryer", "Dryer", "Bedroom & laundry"),
    ("iron", "Iron", "Bedroom & laundry"),
    ("extra_pillows_blankets", "Extra pillows and blankets", "Bedroom & laundry"),
    ("tv", "TV", "Entertainment"),
    ("sound_system", "Sound system", "Entertainment"),
    ("air_conditioning", "Air conditioning", "Heating & cooling"),
    ("heating", "Heating", "Heating & cooling"),
    ("ceiling_fan", "Ceiling fan", "Heating & cooling"),
    ("wifi", "Wi-Fi", "Internet & workspace"),
    ("dedicated_workspace", "Dedicated workspace", "Internet & workspace"),
    ("kitchen", "Kitchen", "Kitchen & dining"),
    ("refrigerator", "Refrigerator", "Kitchen & dining"),
    ("microwave", "Microwave", "Kitchen & dining"),
    ("cooking_basics", "Cooking basics", "Kitchen & dining"),
    ("dining_table", "Dining table", "Kitchen & dining"),
    ("smoke_alarm", "Smoke alarm", "Safety"),
    ("carbon_monoxide_alarm", "Carbon monoxide alarm", "Safety"),
    ("fire_extinguisher", "Fire extinguisher", "Safety"),
    ("first_aid_kit", "First-aid kit", "Safety"),
    ("balcony", "Balcony", "Outdoor"),
    ("patio", "Patio", "Outdoor"),
    ("garden", "Garden", "Outdoor"),
    ("outdoor_furniture", "Outdoor furniture", "Outdoor"),
    ("free_parking", "Free parking", "Parking & facilities"),
    ("swimming_pool", "Swimming pool", "Parking & facilities"),
)

AMENITY_KEYS = tuple(key for key, _label, _category in AMENITY_CATALOG)
AMENITY_KEY_SET = frozenset(AMENITY_KEYS)


def default_amenities() -> dict[str, bool]:
    """Return the canonical all-false configuration for a new listing."""
    return {key: False for key in AMENITY_KEYS}


def stored_amenities(document: object) -> dict[str, bool] | None:
    """Return a configured amenity object, or None for legacy listings.

    Only known keys with real boolean values are returned. A missing or empty
    field, or one containing only malformed entries, is treated as "not
    configured" rather than advertising every facility as unavailable.
    """
    raw = document.get("amenities") if isinstance(document, dict) else None
    if not isinstance(raw, dict) or not raw:
        return None

    clean = {
        key: value
        for key, value in raw.items()
        if key in AMENITY_KEY_SET and isinstance(value, bool)
    }
    return clean or None
