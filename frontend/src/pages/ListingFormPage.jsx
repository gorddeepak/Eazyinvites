import { useEffect, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";

import {
  createListing,
  deleteListingPhoto,
  generateDescription,
  getListing,
  reorderListingImages,
  updateListing,
  uploadImage,
  uploadListingImage,
} from "../api";
import { useAuth } from "../auth";
import {
  EMPTY_AMENITIES,
  amenitiesFromListing,
} from "../amenities";
import { LISTING_CATEGORIES } from "../categories";
import AmenitiesEditor from "../components/AmenitiesEditor";
import PropertyPhotos from "../components/PropertyPhotos";
import { Alert, AlertDescription, AlertTitle } from "../components/ui/alert";
import { Button } from "../components/ui/button";

const labelClass =
  "block text-[10px] font-bold uppercase tracking-[0.16em] text-sand";
const inputClass =
  "mt-1 w-full rounded-xl border border-clay bg-linen px-4 py-3 text-sm text-ink outline-none transition focus:border-earth";
const buttonClass =
  "rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink disabled:cursor-not-allowed disabled:opacity-60";
const secondaryButtonClass =
  "rounded-full border border-clay px-5 py-2 text-sm font-semibold text-earth transition hover:border-sand disabled:cursor-not-allowed disabled:opacity-60";

// The provider accepts these formats and this size; the API re-checks both.
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const MAX_LISTING_IMAGES = 10;
const ACCEPTED_IMAGE_TYPES = [
  "image/png",
  "image/jpeg",
  "image/jpg",
  "image/webp",
];

function localPhotoId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `local-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const EMPTY_FORM = {
  title: "",
  description: "",
  price: "",
  location: "",
  country: "",
  category: LISTING_CATEGORIES[0],
  max_guests: "",
  bedrooms: "",
  beds: "",
  bathrooms: "",
};

const CAPACITY_FIELDS = ["max_guests", "bedrooms", "beds", "bathrooms"];

function numberFromForm(value) {
  return value === "" ? undefined : Number(value);
}

function FormSkeleton() {
  return (
    <div className="mx-auto max-w-2xl animate-pulse px-4 py-10 sm:px-6">
      <div className="h-3 w-20 rounded bg-clay" />
      <div className="mt-3 h-9 w-1/2 rounded bg-clay" />
      <div className="mt-8 space-y-5">
        {Array.from({ length: 5 }, (_, index) => (
          <div key={index}>
            <div className="h-2.5 w-24 rounded bg-clay" />
            <div className="mt-2 h-11 w-full rounded-xl bg-clay" />
          </div>
        ))}
      </div>
    </div>
  );
}

export default function ListingFormPage() {
  const { listingId } = useParams();
  const editing = Boolean(listingId);
  const { user, status: authStatus } = useAuth();
  const navigate = useNavigate();

  const [loadStatus, setLoadStatus] = useState(editing ? "loading" : "ready");
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const [form, setForm] = useState(EMPTY_FORM);
  const [images, setImages] = useState([]);
  const [amenities, setAmenities] = useState(() => ({ ...EMPTY_AMENITIES }));
  const [amenitiesDirty, setAmenitiesDirty] = useState(false);

  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [imageError, setImageError] = useState("");
  const [removingImageId, setRemovingImageId] = useState(null);
  const [reorderingImages, setReorderingImages] = useState(false);

  const [formError, setFormError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitting, setSubmitting] = useState(false);

  const [aiStatus, setAiStatus] = useState("idle");
  const [aiError, setAiError] = useState("");
  const [aiSuggestion, setAiSuggestion] = useState("");

  useEffect(() => {
    if (!editing || !user) {
      return undefined;
    }

    let active = true;
    setLoadStatus("loading");
    setLoadError("");

    getListing(listingId)
      .then((listing) => {
        if (!active) return;

        if (!listing.owner || listing.owner.id !== user.id) {
          // The API returns 404 for other people's listings; match that so the
          // page does not confirm that someone else's listing exists.
          setLoadStatus("notfound");
          return;
        }

        setForm({
          title: listing.title || "",
          description: listing.description || "",
          price:
            typeof listing.price === "number" ? String(listing.price) : "",
          location: listing.location || "",
          country: listing.country || "",
          category: listing.category || LISTING_CATEGORIES[0],
          max_guests:
            typeof listing.max_guests === "number"
              ? String(listing.max_guests)
              : "",
          bedrooms:
            typeof listing.bedrooms === "number"
              ? String(listing.bedrooms)
              : "",
          beds:
            typeof listing.beds === "number" ? String(listing.beds) : "",
          bathrooms:
            typeof listing.bathrooms === "number"
              ? String(listing.bathrooms)
              : "",
        });
        setImages(Array.isArray(listing.images) ? listing.images : []);
        setAmenities(amenitiesFromListing(listing.amenities));
        setAmenitiesDirty(false);
        setLoadStatus("ready");
      })
      .catch((requestError) => {
        if (!active) return;
        if (requestError.status === 400 || requestError.status === 404) {
          setLoadStatus("notfound");
          return;
        }
        setLoadError(requestError.message);
        setLoadStatus("error");
      });

    return () => {
      active = false;
    };
  }, [editing, listingId, user, reloadKey]);

  if (authStatus === "loading") {
    return (
      <p className="mx-auto max-w-md px-4 py-24 text-center text-sm text-sand">
        Checking your session…
      </p>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (editing && loadStatus === "loading") {
    return <FormSkeleton />;
  }

  if (editing && loadStatus === "notfound") {
    return (
      <div className="mx-auto max-w-2xl px-4 py-24 text-center sm:px-6">
        <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
          Stay not found
        </p>
        <h1 className="mt-3 font-display text-3xl font-bold text-ink">
          We couldn't find a listing you can edit.
        </h1>
        <Link
          to="/my-listings"
          className="mt-6 inline-block rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
        >
          Back to my listings
        </Link>
      </div>
    );
  }

  if (editing && loadStatus === "error") {
    return (
      <div className="mx-auto max-w-2xl px-4 py-24 text-center sm:px-6">
        <h1 className="font-display text-3xl font-bold text-ink">
          We couldn't load this listing.
        </h1>
        <p className="mx-auto mt-3 max-w-md text-sm text-sand">
          {loadError || "The listings API is unavailable."}
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <button
            type="button"
            onClick={() => setReloadKey((key) => key + 1)}
            className={buttonClass}
          >
            Try again
          </button>
          <Link to="/my-listings" className={secondaryButtonClass}>
            My listings
          </Link>
        </div>
      </div>
    );
  }

  function updateField(event) {
    const { name, value } = event.target;
    setForm((current) => ({ ...current, [name]: value }));
    setFieldErrors((current) => {
      if (!current[name]) {
        return current;
      }
      const next = { ...current };
      delete next[name];
      return next;
    });
    // A suggestion made from older field values should not linger.
    setAiSuggestion("");
  }

  function handleAmenityToggle(key, checked) {
    setAmenities((current) => ({ ...current, [key]: checked }));
    setAmenitiesDirty(true);
  }

  async function handleGenerateDescription() {
    if (aiStatus === "loading") {
      return;
    }

    setAiError("");
    setAiSuggestion("");

    const title = form.title.trim();
    const location = form.location.trim();
    if (!title || !location) {
      setAiError(
        "Add a title and location first so the AI has something to work with."
      );
      return;
    }

    setAiStatus("loading");
    try {
      const result = await generateDescription({
        title,
        location,
        country: form.country.trim() || undefined,
        category: form.category,
        details: form.description.trim() || undefined,
      });
      setAiSuggestion(result.description);
    } catch (requestError) {
      setAiError(requestError.message);
    } finally {
      setAiStatus("idle");
    }
  }

  function applySuggestion() {
    setForm((current) => ({ ...current, description: aiSuggestion }));
    setAiSuggestion("");
    setAiError("");
  }

  function validate() {
    const errors = {};

    if (!form.title.trim()) {
      errors.title = "Please enter a title.";
    }
    if (!form.description.trim()) {
      errors.description = "Please enter a description.";
    }

    const price = Number(form.price);
    if (
      form.price === "" ||
      !Number.isFinite(price) ||
      !Number.isInteger(price) ||
      price < 0
    ) {
      errors.price = "Enter the nightly price as a whole number of rupees.";
    }

    if (!form.location.trim()) {
      errors.location = "Please enter a location.";
    }
    if (!form.country.trim()) {
      errors.country = "Please enter a country.";
    }
    if (!LISTING_CATEGORIES.includes(form.category)) {
      errors.category = "Please choose a category.";
    }
    if (!editing && images.length === 0) {
      errors.images = "Please add at least one photo for your listing.";
    }

    // New listings always provide their capacity. When editing, an empty
    // field means "leave the saved value unchanged", which keeps legacy
    // listings editable without inventing values for them.
    const capacityRequired = !editing;
    const capacityRules = [
      ["max_guests", 1, "Enter at least 1 guest."],
      ["bedrooms", 0, "Enter 0 or more bedrooms."],
      ["beds", 1, "Enter at least 1 bed."],
      ["bathrooms", 0, "Enter a bathroom count greater than 0."],
    ];

    for (const [field, minimum, message] of capacityRules) {
      const raw = form[field];
      if (raw === "") {
        if (capacityRequired) {
          errors[field] = message;
        }
        continue;
      }
      const value = Number(raw);
      if (!Number.isFinite(value) || value < minimum) {
        errors[field] = message;
      } else if (field !== "bathrooms" && !Number.isInteger(value)) {
        errors[field] = message;
      } else if (field === "bathrooms" && value <= 0) {
        errors[field] = message;
      }
    }

    return errors;
  }

  async function handleAddFiles(files) {
    if (submitting || uploading || removingImageId || reorderingImages) {
      return;
    }

    setImageError("");
    const available = MAX_LISTING_IMAGES - images.length;
    if (available <= 0) {
      setImageError("You have reached the 10-photo limit.");
      return;
    }

    const accepted = [];
    let validationError = "";
    for (const file of files) {
      if (file.type && !ACCEPTED_IMAGE_TYPES.includes(file.type)) {
        validationError = "Choose a PNG, JPEG or WebP image.";
        continue;
      }
      if (file.size > MAX_IMAGE_BYTES) {
        validationError = "Images must be 5 MB or smaller.";
        continue;
      }
      accepted.push(file);
    }

    const selected = accepted.slice(0, available);
    if (accepted.length > available) {
      validationError = `You can add ${available} more ${
        available === 1 ? "photo" : "photos"
      }.`;
    }
    if (selected.length === 0) {
      setImageError(validationError || "Choose at least one image.");
      return;
    }
    if (validationError) {
      setImageError(validationError);
    }

    setUploading(true);
    setUploadProgress({ current: 0, total: selected.length });
    try {
      let latest = images;
      for (let index = 0; index < selected.length; index += 1) {
        setUploadProgress({ current: index + 1, total: selected.length });
        if (editing) {
          // Existing listings attach photos immediately through the image API.
          const data = await uploadListingImage(listingId, selected[index]);
          latest = data.images;
        } else {
          // New listings upload first and send the ordered array on create.
          const stored = await uploadImage(selected[index]);
          latest = [...latest, { ...stored, id: localPhotoId() }];
        }
        setImages(latest);
      }
    } catch (requestError) {
      setImageError(requestError.message);
    } finally {
      setUploading(false);
      setUploadProgress(null);
    }
  }

  async function handleRemoveImage(image) {
    if (submitting || uploading || removingImageId || reorderingImages) {
      return;
    }

    if (!window.confirm("Remove this photo from the listing?")) {
      return;
    }

    setImageError("");

    if (!editing) {
      // The photo was uploaded but never attached to a listing.
      setImages((current) =>
        current.filter((item) => item.id !== image.id),
      );
      return;
    }

    setRemovingImageId(image.id);
    try {
      const data = await deleteListingPhoto(listingId, image.id);
      setImages(data.images);
    } catch (requestError) {
      setImageError(requestError.message);
    } finally {
      setRemovingImageId(null);
    }
  }

  async function applyImageOrder(nextImages) {
    const previous = images;
    setImages(nextImages);
    if (!editing) {
      return;
    }

    setImageError("");
    setReorderingImages(true);
    try {
      const data = await reorderListingImages(
        listingId,
        nextImages.map((image) => image.id),
      );
      setImages(data.images);
    } catch (requestError) {
      setImages(previous);
      setImageError(requestError.message);
    } finally {
      setReorderingImages(false);
    }
  }

  function handleMoveImage(index, direction) {
    const target = index + direction;
    if (
      submitting ||
      uploading ||
      removingImageId ||
      reorderingImages ||
      target < 0 ||
      target >= images.length
    ) {
      return;
    }

    const next = [...images];
    [next[index], next[target]] = [next[target], next[index]];
    applyImageOrder(next);
  }

  function handleSetCover(index) {
    if (
      submitting ||
      uploading ||
      removingImageId ||
      reorderingImages ||
      index <= 0 ||
      index >= images.length
    ) {
      return;
    }

    applyImageOrder([
      images[index],
      ...images.filter((_, imageIndex) => imageIndex !== index),
    ]);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting || uploading || removingImageId || reorderingImages) {
      return;
    }

    const problems = validate();
    setFieldErrors(problems);
    if (Object.keys(problems).length > 0) {
      setFormError(Object.values(problems)[0]);
      return;
    }

    setFormError("");
    setSubmitting(true);

    const payload = {
      title: form.title.trim(),
      description: form.description.trim(),
      price: Number(form.price),
      location: form.location.trim(),
      country: form.country.trim(),
      category: form.category,
    };
    for (const field of CAPACITY_FIELDS) {
      const value = numberFromForm(form[field]);
      if (value !== undefined) {
        payload[field] = value;
      }
    }
    if (!editing) {
      // Photos are uploaded before the listing exists. Sending the ordered
      // array preserves the cover and the host's chosen order.
      payload.images = images.map(({ url, filename }) => ({ url, filename }));
      // A new listing always saves the complete amenity catalogue.
      payload.amenities = amenities;
    } else if (amenitiesDirty) {
      // Unrelated edits omit the field so an older listing keeps its saved
      // amenities, including a listing that has never configured any.
      payload.amenities = amenities;
    }

    try {
      if (editing) {
        const updated = await updateListing(listingId, payload);
        navigate(`/listings/${updated.id}`, { replace: true });
      } else {
        const created = await createListing(payload);
        navigate(`/listings/${created.id}`, { replace: true });
      }
    } catch (requestError) {
      setFormError(requestError.message);
      setSubmitting(false);
    }
  }

  const busy =
    submitting || uploading || Boolean(removingImageId) || reorderingImages;

  return (
    <div className="mx-auto max-w-2xl px-4 py-10 sm:px-6">
      <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
        {editing ? "Edit listing" : "New listing"}
      </p>
      <h1 className="mt-1 font-display text-3xl font-bold text-ink">
        {editing ? "Update your stay" : "Create a new listing"}
      </h1>
      <p className="mt-2 text-sm text-sand">
        {editing
          ? "Changes are visible to guests as soon as you save."
          : "Share your space with guests on EazyInvites."}
      </p>

      <form className="mt-8 space-y-5" onSubmit={handleSubmit} noValidate>
        {formError && (
          <p
            role="alert"
            className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
          >
            {formError}
          </p>
        )}

        <div>
          <label className={labelClass} htmlFor="title">
            Title
          </label>
          <input
            id="title"
            name="title"
            type="text"
            required
            className={inputClass}
            placeholder="e.g. Cozy cabin in the woods"
            value={form.title}
            onChange={updateField}
          />
        </div>

        <div>
          <label className={labelClass} htmlFor="description">
            Description
          </label>
          <textarea
            id="description"
            name="description"
            rows={4}
            required
            className={inputClass}
            placeholder="Describe the space, the views, and what makes it special."
            value={form.description}
            onChange={updateField}
          />

          <div className="mt-3 flex flex-wrap items-center gap-3">
            <Button
              type="button"
              variant="outline"
              onClick={handleGenerateDescription}
              disabled={aiStatus === "loading" || busy}
              className="rounded-full border-clay px-5 text-earth hover:border-sand"
            >
              {aiStatus === "loading"
                ? "Generating…"
                : form.description.trim()
                  ? "Refine with AI"
                  : "Generate with AI"}
            </Button>
            <span className="text-xs text-sand">
              Uses the title, location, category, and any text you have written.
            </span>
          </div>

          {aiError && (
            <Alert variant="destructive" className="mt-3 border-red-200">
              <AlertTitle>Description not generated</AlertTitle>
              <AlertDescription>{aiError}</AlertDescription>
            </Alert>
          )}

          {aiSuggestion && (
            <Alert className="mt-3 border-clay bg-linen">
              <AlertTitle>Suggested description</AlertTitle>
              <AlertDescription>
                <p className="mt-1 whitespace-pre-line text-ink">
                  {aiSuggestion}
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button
                    type="button"
                    size="sm"
                    onClick={applySuggestion}
                    className="rounded-full bg-earth px-4 text-linen hover:bg-ink"
                  >
                    Use this description
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setAiSuggestion("")}
                    className="rounded-full"
                  >
                    Discard
                  </Button>
                </div>
              </AlertDescription>
            </Alert>
          )}
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <label className={labelClass} htmlFor="price">
              Price per night (₹)
            </label>
            <input
              id="price"
              name="price"
              type="number"
              min="0"
              step="1"
              required
              className={inputClass}
              placeholder="e.g. 2500"
              value={form.price}
              onChange={updateField}
            />
          </div>

          <div>
            <label className={labelClass} htmlFor="category">
              Category
            </label>
            <select
              id="category"
              name="category"
              required
              className={inputClass}
              value={form.category}
              onChange={updateField}
            >
              {LISTING_CATEGORIES.map((category) => (
                <option key={category} value={category}>
                  {category}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <label className={labelClass} htmlFor="location">
              Location
            </label>
            <input
              id="location"
              name="location"
              type="text"
              required
              className={inputClass}
              placeholder="e.g. Manali"
              value={form.location}
              onChange={updateField}
            />
          </div>

          <div>
            <label className={labelClass} htmlFor="country">
              Country
            </label>
            <input
              id="country"
              name="country"
              type="text"
              required
              className={inputClass}
              placeholder="e.g. India"
              value={form.country}
              onChange={updateField}
            />
          </div>
        </div>

        <p className="text-xs text-sand">
          We look up the location with MapTiler to show it on the listing map.
        </p>

        <div>
          <h2 className="font-display text-lg font-bold text-ink">
            Property details
          </h2>
          <p className="mt-1 text-xs text-sand">
            Tell guests how many people the stay comfortably hosts.
          </p>

          <div className="mt-4 grid gap-5 sm:grid-cols-2">
            <div>
              <label className={labelClass} htmlFor="max_guests">
                Maximum guests
              </label>
              <input
                id="max_guests"
                name="max_guests"
                type="number"
                min="1"
                step="1"
                required={!editing}
                className={inputClass}
                placeholder="e.g. 6"
                value={form.max_guests}
                onChange={updateField}
              />
              {fieldErrors.max_guests && (
                <p role="alert" className="mt-1 text-xs text-red-600">
                  {fieldErrors.max_guests}
                </p>
              )}
            </div>

            <div>
              <label className={labelClass} htmlFor="bedrooms">
                Bedrooms
              </label>
              <input
                id="bedrooms"
                name="bedrooms"
                type="number"
                min="0"
                step="1"
                required={!editing}
                className={inputClass}
                placeholder="e.g. 3"
                value={form.bedrooms}
                onChange={updateField}
              />
              {fieldErrors.bedrooms && (
                <p role="alert" className="mt-1 text-xs text-red-600">
                  {fieldErrors.bedrooms}
                </p>
              )}
            </div>

            <div>
              <label className={labelClass} htmlFor="beds">
                Beds
              </label>
              <input
                id="beds"
                name="beds"
                type="number"
                min="1"
                step="1"
                required={!editing}
                className={inputClass}
                placeholder="e.g. 4"
                value={form.beds}
                onChange={updateField}
              />
              {fieldErrors.beds && (
                <p role="alert" className="mt-1 text-xs text-red-600">
                  {fieldErrors.beds}
                </p>
              )}
            </div>

            <div>
              <label className={labelClass} htmlFor="bathrooms">
                Bathrooms
              </label>
              <input
                id="bathrooms"
                name="bathrooms"
                type="number"
                min="0.5"
                step="0.5"
                required={!editing}
                className={inputClass}
                placeholder="e.g. 2.5"
                value={form.bathrooms}
                onChange={updateField}
              />
              {fieldErrors.bathrooms && (
                <p role="alert" className="mt-1 text-xs text-red-600">
                  {fieldErrors.bathrooms}
                </p>
              )}
            </div>
          </div>
        </div>

        <PropertyPhotos
          images={images}
          maxImages={MAX_LISTING_IMAGES}
          uploading={uploading}
          uploadProgress={uploadProgress}
          busy={busy}
          error={imageError}
          onAddFiles={handleAddFiles}
          onRemove={handleRemoveImage}
          onMove={handleMoveImage}
          onSetCover={handleSetCover}
        />

        <AmenitiesEditor
          value={amenities}
          onToggle={handleAmenityToggle}
          disabled={busy}
        />

        <div className="flex flex-wrap items-center gap-3 pt-2">
          <button type="submit" disabled={busy} className={buttonClass}>
            {submitting
              ? editing
                ? "Saving…"
                : "Creating…"
              : editing
                ? "Save changes"
                : "Create listing"}
          </button>
          <Link
            to={editing ? `/listings/${listingId}` : "/my-listings"}
            className={secondaryButtonClass}
          >
            Cancel
          </Link>
        </div>
      </form>
    </div>
  );
}
