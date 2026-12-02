import {
  Armchair,
  Bath,
  BedDouble,
  BellRing,
  BriefcaseMedical,
  Car,
  CookingPot,
  Droplets,
  Fan,
  Fence,
  FireExtinguisher,
  Heater,
  Laptop,
  Microwave,
  Refrigerator,
  ShieldCheck,
  Shirt,
  ShowerHead,
  Snowflake,
  Sparkles,
  Speaker,
  Table,
  TreePine,
  Tv,
  Umbrella,
  UtensilsCrossed,
  WashingMachine,
  WavesLadder,
  Wifi,
  Wind,
} from "lucide-react";

// Keep these keys and categories synchronized with backend/app/amenities.py.
// The backend validates the same 31 snake_case keys.
export const AMENITY_CATEGORIES = [
  {
    key: "bathroom",
    label: "Bathroom",
    amenities: [
      { key: "bath", label: "Bath", icon: Bath },
      { key: "hair_dryer", label: "Hair dryer", icon: Wind },
      { key: "cleaning_products", label: "Cleaning products", icon: Sparkles },
      { key: "shampoo", label: "Shampoo", icon: Droplets },
      { key: "hot_water", label: "Hot water", icon: ShowerHead },
    ],
  },
  {
    key: "bedroom_laundry",
    label: "Bedroom & laundry",
    amenities: [
      { key: "washing_machine", label: "Washing machine", icon: WashingMachine },
      { key: "dryer", label: "Dryer", icon: Wind },
      { key: "iron", label: "Iron", icon: Shirt },
      {
        key: "extra_pillows_blankets",
        label: "Extra pillows and blankets",
        icon: BedDouble,
      },
    ],
  },
  {
    key: "entertainment",
    label: "Entertainment",
    amenities: [
      { key: "tv", label: "TV", icon: Tv },
      { key: "sound_system", label: "Sound system", icon: Speaker },
    ],
  },
  {
    key: "heating_cooling",
    label: "Heating & cooling",
    amenities: [
      { key: "air_conditioning", label: "Air conditioning", icon: Snowflake },
      { key: "heating", label: "Heating", icon: Heater },
      { key: "ceiling_fan", label: "Ceiling fan", icon: Fan },
    ],
  },
  {
    key: "internet_workspace",
    label: "Internet & workspace",
    amenities: [
      { key: "wifi", label: "Wi-Fi", icon: Wifi },
      { key: "dedicated_workspace", label: "Dedicated workspace", icon: Laptop },
    ],
  },
  {
    key: "kitchen_dining",
    label: "Kitchen & dining",
    amenities: [
      { key: "kitchen", label: "Kitchen", icon: UtensilsCrossed },
      { key: "refrigerator", label: "Refrigerator", icon: Refrigerator },
      { key: "microwave", label: "Microwave", icon: Microwave },
      { key: "cooking_basics", label: "Cooking basics", icon: CookingPot },
      { key: "dining_table", label: "Dining table", icon: Table },
    ],
  },
  {
    key: "safety",
    label: "Safety",
    amenities: [
      { key: "smoke_alarm", label: "Smoke alarm", icon: BellRing },
      {
        key: "carbon_monoxide_alarm",
        label: "Carbon monoxide alarm",
        icon: ShieldCheck,
      },
      { key: "fire_extinguisher", label: "Fire extinguisher", icon: FireExtinguisher },
      { key: "first_aid_kit", label: "First-aid kit", icon: BriefcaseMedical },
    ],
  },
  {
    key: "outdoor",
    label: "Outdoor",
    amenities: [
      { key: "balcony", label: "Balcony", icon: Fence },
      { key: "patio", label: "Patio", icon: Umbrella },
      { key: "garden", label: "Garden", icon: TreePine },
      { key: "outdoor_furniture", label: "Outdoor furniture", icon: Armchair },
    ],
  },
  {
    key: "parking_facilities",
    label: "Parking & facilities",
    amenities: [
      { key: "free_parking", label: "Free parking", icon: Car },
      { key: "swimming_pool", label: "Swimming pool", icon: WavesLadder },
    ],
  },
];

export const AMENITIES = AMENITY_CATEGORIES.flatMap((category) =>
  category.amenities.map((amenity) => ({
    ...amenity,
    category: category.key,
    categoryLabel: category.label,
  })),
);

export const AMENITY_BY_KEY = Object.fromEntries(
  AMENITIES.map((amenity) => [amenity.key, amenity]),
);

export const AMENITY_KEYS = AMENITIES.map((amenity) => amenity.key);

export const EMPTY_AMENITIES = Object.fromEntries(
  AMENITY_KEYS.map((key) => [key, false]),
);

// Fixed featured list shown before the guest opens the full catalogue.
export const FEATURED_AMENITY_KEYS = [
  "wifi",
  "kitchen",
  "air_conditioning",
  "tv",
  "free_parking",
  "swimming_pool",
  "hot_water",
  "hair_dryer",
  "washing_machine",
  "smoke_alarm",
];

export const FEATURED_AMENITIES = FEATURED_AMENITY_KEYS.map(
  (key) => AMENITY_BY_KEY[key],
);

export const AMENITY_COUNT = AMENITIES.length;

/** Return the complete form state, treating missing keys as unavailable. */
export function amenitiesFromListing(value) {
  const amenities = { ...EMPTY_AMENITIES };
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return amenities;
  }

  for (const key of AMENITY_KEYS) {
    if (typeof value[key] === "boolean") {
      amenities[key] = value[key];
    }
  }
  return amenities;
}

/**
 * Return a configured amenity object for guest display, or null when the host
 * has never saved amenities. An all-false object is still a configured object.
 */
export function configuredAmenities(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }

  const hasBoolean = AMENITY_KEYS.some((key) => typeof value[key] === "boolean");
  if (!hasBoolean) {
    return null;
  }
  return amenitiesFromListing(value);
}
