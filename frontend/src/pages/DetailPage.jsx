import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ChevronDown, Minus, Plus } from "lucide-react";
import {
  addMonths,
  compareDays,
  nightsBetween,
  startOfDay,
  startOfMonth,
} from "devignerui/date-range";

import {
  createBooking,
  deleteListing,
  getListing,
  getListingAvailability,
} from "../api";
import { useAuth } from "../auth";
import {
  getUnavailableStatus,
  isDateInWindow,
  isRangeInWindow,
  parseDateOnly,
  rangeHasUnavailableNights,
  toDateOnly,
} from "../bookingDates";
import AmenitiesSection from "../components/AmenitiesSection";
import ListingGallery from "../components/ListingGallery";
import ReviewsSection from "../components/ReviewsSection";
import {
  AvailabilityCalendar,
  DEFAULT_DATE_RANGE_PRESETS,
} from "../components/ui/date-range-picker";
import { formatAmount, formatDate, formatDateOnly, formatPrice } from "../format";

// MapLibre is large, so it is only downloaded when a detail page needs it.
const ListingMap = lazy(() => import("../components/ListingMap"));

// Load three months at a time. The desktop picker shows two months, so the
// extra month lets the guest page forward once without another request.
const AVAILABILITY_WINDOW_MONTHS = 3;
const REQUIRED_VISIBLE_MONTHS = 2;

const labelClass =
  "block text-[10px] font-bold uppercase tracking-[0.16em] text-sand";
const inputClass =
  "mt-1 w-full rounded-xl border border-clay bg-linen px-4 py-3 text-sm text-ink outline-none transition focus:border-earth";

function availabilityWindowFor(month) {
  const start = startOfMonth(month);
  return {
    start: toDateOnly(start),
    end: toDateOnly(addMonths(start, AVAILABILITY_WINDOW_MONTHS)),
  };
}

function windowCoversMonth(window, month) {
  if (!window) {
    return false;
  }

  const start = startOfMonth(month);
  const requiredStart = toDateOnly(start);
  const requiredEnd = toDateOnly(addMonths(start, REQUIRED_VISIBLE_MONTHS));
  return window.start <= requiredStart && window.end >= requiredEnd;
}

function rangeFromSearch(search) {
  const params = new URLSearchParams(search);
  const start = parseDateOnly(params.get("check_in"));
  const end = parseDateOnly(params.get("check_out"));
  if (!start || !end || compareDays(start, end) >= 0) {
    return null;
  }
  return { start, end };
}

function guestsFromSearch(search) {
  const params = new URLSearchParams(search);
  const value = Number(params.get("guests"));
  return Number.isInteger(value) && value >= 1 ? value : 1;
}

function isValidPhone(value) {
  const trimmed = value.trim();
  const digits = (trimmed.match(/\d/g) || []).length;
  return digits >= 7 && /^[+]?[\d\s().-]{7,30}$/.test(trimmed);
}

function DetailSkeleton() {
  return (
    <div className="mx-auto max-w-7xl animate-pulse px-4 py-8 sm:px-6">
      <div className="h-3 w-40 rounded bg-clay" />
      <div className="mt-6 h-3 w-24 rounded bg-clay" />
      <div className="mt-3 h-10 w-2/3 rounded bg-clay" />
      <div className="mt-3 h-4 w-1/3 rounded bg-clay" />
      <div className="mt-6 aspect-[16/9] rounded-3xl bg-clay" />
      <div className="mt-10 grid gap-10 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-3">
          <div className="h-6 w-1/3 rounded bg-clay" />
          <div className="h-4 w-full rounded bg-clay" />
          <div className="h-4 w-5/6 rounded bg-clay" />
          <div className="h-24 w-full rounded-2xl bg-clay" />
        </div>
        <div className="h-56 rounded-3xl bg-clay" />
      </div>
    </div>
  );
}

export default function DetailPage() {
  const { listingId } = useParams();
  const { user, status: authStatus } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [listing, setListing] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [descriptionExpanded, setDescriptionExpanded] = useState(false);
  const [descriptionOverflows, setDescriptionOverflows] = useState(false);
  const descriptionRef = useRef(null);

  const [bookingRange, setBookingRange] = useState(() =>
    rangeFromSearch(location.search),
  );
  const [guests, setGuests] = useState(() =>
    guestsFromSearch(location.search),
  );
  const [guestPhone, setGuestPhone] = useState("");
  const [guestMessage, setGuestMessage] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [bookingError, setBookingError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [createdBooking, setCreatedBooking] = useState(null);
  const [authExpired, setAuthExpired] = useState(false);

  const today = useMemo(() => startOfDay(new Date()), []);
  const [calendarMonth, setCalendarMonth] = useState(() =>
    startOfMonth(new Date()),
  );
  const [requestedWindow, setRequestedWindow] = useState(() =>
    availabilityWindowFor(startOfMonth(new Date())),
  );
  const [availability, setAvailability] = useState({
    status: "loading",
    window: null,
    ranges: [],
    error: "",
  });
  const [availabilityRetry, setAvailabilityRetry] = useState(0);
  const availabilityCache = useRef(new Map());
  const inFlightRequests = useRef(new Map());
  const previousListingId = useRef(listingId);

  useEffect(() => {
    let active = true;
    setStatus("loading");
    setError(null);

    getListing(listingId)
      .then((data) => {
        if (!active) return;
        setListing(data);
        setStatus("ready");
      })
      .catch((requestError) => {
        if (!active) return;
        setError(requestError);
        setStatus("error");
      });

    return () => {
      active = false;
    };
  }, [listingId, reloadKey]);

  // A detail page can stay mounted when the route parameter changes. Reset the
  // booking and availability state so the previous stay's dates never leak.
  useEffect(() => {
    if (previousListingId.current === listingId) {
      return;
    }
    previousListingId.current = listingId;

    const month = startOfMonth(new Date());
    setBookingRange(rangeFromSearch(location.search));
    setGuests(guestsFromSearch(location.search));
    setGuestPhone("");
    setGuestMessage("");
    setFieldErrors({});
    setBookingError("");
    setCreatedBooking(null);
    setAuthExpired(false);
    setDescriptionExpanded(false);
    setDescriptionOverflows(false);
    setCalendarMonth(month);
    setRequestedWindow(availabilityWindowFor(month));
    setAvailability({
      status: "loading",
      window: null,
      ranges: [],
      error: "",
    });
  }, [listingId, location.search]);

  // Only offer the description toggle when the clamped preview actually hides
  // text. Measuring avoids showing "Read more" for short descriptions.
  useEffect(() => {
    if (!listing || descriptionExpanded) {
      return undefined;
    }

    const node = descriptionRef.current;
    if (!node) {
      return undefined;
    }

    const measure = () => {
      setDescriptionOverflows(node.scrollHeight > node.clientHeight + 1);
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [listing, descriptionExpanded]);

  // Keep the selected guest count within the listing's configured capacity.
  // Legacy listings have no maximum, so their current behaviour is unchanged.
  useEffect(() => {
    const configuredMax =
      listing &&
      typeof listing.max_guests === "number" &&
      listing.max_guests >= 1
        ? listing.max_guests
        : null;
    if (configuredMax === null) {
      return;
    }
    setGuests((current) => Math.min(current, configuredMax));
  }, [listing]);

  // Fetch a wider window whenever the visible months move beyond the loaded
  // one. A covered month change reuses the existing request.
  useEffect(() => {
    if (!listing) {
      return;
    }

    setRequestedWindow((current) =>
      windowCoversMonth(current, calendarMonth)
        ? current
        : availabilityWindowFor(calendarMonth),
    );
  }, [listing, calendarMonth]);

  useEffect(() => {
    if (!listing || !requestedWindow) {
      return undefined;
    }

    const key = `${listing.id}|${requestedWindow.start}|${requestedWindow.end}`;
    const cached = availabilityCache.current.get(key);
    if (cached) {
      setAvailability({
        status: "ready",
        window: requestedWindow,
        ranges: cached,
        error: "",
      });
      return undefined;
    }

    let active = true;
    setAvailability((current) => ({
      ...current,
      status: "loading",
      error: "",
    }));

    // StrictMode runs effects twice in development. Share the in-flight
    // promise so the same window is never requested twice.
    let promise = inFlightRequests.current.get(key);
    if (!promise) {
      promise = getListingAvailability(
        listing.id,
        requestedWindow.start,
        requestedWindow.end,
      );
      inFlightRequests.current.set(key, promise);
      promise
        .then((data) => {
          availabilityCache.current.set(key, data.unavailable_ranges);
        })
        .catch(() => {})
        .finally(() => {
          inFlightRequests.current.delete(key);
        });
    }

    promise
      .then((data) => {
        if (!active) return;
        setAvailability({
          status: "ready",
          window: requestedWindow,
          ranges: data.unavailable_ranges,
          error: "",
        });
      })
      .catch((requestError) => {
        if (!active) return;
        setAvailability({
          status: "error",
          window: null,
          ranges: [],
          error:
            requestError.message || "We couldn't load availability for this stay.",
        });
      });

    return () => {
      active = false;
    };
  }, [listing, requestedWindow, availabilityRetry]);

  const availabilityReady =
    availability.status === "ready" &&
    windowCoversMonth(availability.window, calendarMonth);

  const isDateDisabled = useCallback(
    (date) => {
      if (!availabilityReady) {
        return true;
      }
      if (!isDateInWindow(date, availability.window)) {
        return true;
      }
      return Boolean(getUnavailableStatus(date, availability.ranges));
    },
    [availabilityReady, availability.window, availability.ranges],
  );

  const getDateStatus = useCallback(
    (date) => {
      if (!availabilityReady) {
        return null;
      }
      return getUnavailableStatus(date, availability.ranges);
    },
    [availabilityReady, availability.ranges],
  );

  function refreshAvailability() {
    if (listing) {
      availabilityCache.current.delete(
        `${listing.id}|${requestedWindow.start}|${requestedWindow.end}`,
      );
      if (availability.window) {
        availabilityCache.current.delete(
          `${listing.id}|${availability.window.start}|${availability.window.end}`,
        );
      }
    }

    setAvailability((current) => ({
      ...current,
      status: "loading",
      error: "",
    }));
    setAvailabilityRetry((value) => value + 1);
  }

  if (status === "loading") {
    return <DetailSkeleton />;
  }

  if (status === "error") {
    const notFound = error.status === 400 || error.status === 404;

    return (
      <div className="mx-auto max-w-2xl px-4 py-24 text-center sm:px-6">
        <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
          {notFound ? "Stay not found" : "Unable to load stay"}
        </p>
        <h1 className="mt-3 font-display text-3xl font-bold text-ink">
          {notFound
            ? "We couldn't find that stay."
            : "We couldn't load this stay."}
        </h1>
        <p className="mx-auto mt-3 max-w-md text-sm text-sand">
          {notFound
            ? "It may have been removed, or the link may be incorrect."
            : error.message || "The listings API is unavailable."}
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          {!notFound && (
            <button
              type="button"
              onClick={() => setReloadKey((key) => key + 1)}
              className="rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
            >
              Try again
            </button>
          )}
          <Link
            to="/"
            className={`rounded-full px-6 py-3 text-sm font-semibold transition ${
              notFound
                ? "bg-earth text-linen hover:bg-ink"
                : "border border-clay bg-white/60 text-earth hover:border-sand"
            }`}
          >
            Browse all stays
          </Link>
        </div>
      </div>
    );
  }

  const title = listing.title || "Untitled stay";
  const description = listing.description || "No description provided.";
  const category = listing.category || "Uncategorized";
  const locationText = [listing.location, listing.country]
    .filter(Boolean)
    .join(", ");
  const maxGuests =
    typeof listing.max_guests === "number" && listing.max_guests >= 1
      ? listing.max_guests
      : null;
  const capacityParts = [];
  if (typeof listing.max_guests === "number" && listing.max_guests >= 1) {
    capacityParts.push(
      `${listing.max_guests} ${listing.max_guests === 1 ? "guest" : "guests"}`,
    );
  }
  if (typeof listing.bedrooms === "number" && listing.bedrooms >= 0) {
    capacityParts.push(
      `${listing.bedrooms} ${
        listing.bedrooms === 1 ? "bedroom" : "bedrooms"
      }`,
    );
  }
  if (typeof listing.beds === "number" && listing.beds >= 1) {
    capacityParts.push(
      `${listing.beds} ${listing.beds === 1 ? "bed" : "beds"}`,
    );
  }
  if (typeof listing.bathrooms === "number" && listing.bathrooms > 0) {
    capacityParts.push(
      `${listing.bathrooms} ${
        listing.bathrooms === 1 ? "bathroom" : "bathrooms"
      }`,
    );
  }
  const hostName = listing.owner?.username;
  // Convenience only: the API re-checks ownership on every mutation.
  const isOwner = Boolean(user && listing.owner && listing.owner.id === user.id);

  const nights =
    bookingRange && compareDays(bookingRange.end, bookingRange.start) > 0
      ? nightsBetween(bookingRange.start, bookingRange.end)
      : 0;
  const hasRange = nights >= 1;
  const hasPrice =
    typeof listing.price === "number" &&
    Number.isInteger(listing.price) &&
    listing.price >= 0;
  const estimatedTotal = hasPrice && nights > 0 ? listing.price * nights : null;
  const selectedRangeAvailable =
    hasRange &&
    availabilityReady &&
    isRangeInWindow(bookingRange.start, bookingRange.end, availability.window) &&
    !rangeHasUnavailableNights(
      bookingRange.start,
      bookingRange.end,
      availability.ranges,
    );
  const canSubmit =
    Boolean(user) &&
    !authExpired &&
    !createdBooking &&
    !submitting &&
    hasPrice &&
    maxGuests !== null &&
    selectedRangeAvailable;

  const nextPathParams = new URLSearchParams();
  if (hasRange) {
    nextPathParams.set("check_in", toDateOnly(bookingRange.start));
    nextPathParams.set("check_out", toDateOnly(bookingRange.end));
  }
  if (guests > 1) {
    nextPathParams.set("guests", String(guests));
  }
  const nextQuery = nextPathParams.toString();
  const signInHref = `/login?next=${encodeURIComponent(
    `${location.pathname}${nextQuery ? `?${nextQuery}` : ""}`,
  )}`;

  function clearFieldError(field) {
    setFieldErrors((current) => {
      if (!current[field]) {
        return current;
      }
      const next = { ...current };
      delete next[field];
      return next;
    });
  }

  function handleRangeChange(next) {
    setBookingRange(next);
    clearFieldError("range");
    clearFieldError("availability");
    setBookingError("");
  }

  function changeGuests(delta) {
    setGuests((current) => {
      const next = current + delta;
      if (next < 1) {
        return 1;
      }
      if (maxGuests !== null && next > maxGuests) {
        return maxGuests;
      }
      return next;
    });
  }

  async function handleDelete() {
    if (!window.confirm(`Delete "${title}"? This cannot be undone.`)) {
      return;
    }

    setDeleteError("");
    setDeleting(true);
    try {
      await deleteListing(listing.id);
      navigate("/my-listings", { replace: true });
    } catch (requestError) {
      setDeleteError(requestError.message);
      setDeleting(false);
    }
  }

  async function handleBookingSubmit(event) {
    event.preventDefault();
    if (submitting || createdBooking) {
      return;
    }

    const errors = {};
    if (!hasRange) {
      errors.range =
        "Choose a check-in and check-out date with at least one night.";
    } else if (compareDays(bookingRange.start, startOfDay(new Date())) < 0) {
      errors.range = "Choose dates from today onwards.";
    }
    if (!availabilityReady) {
      errors.availability =
        "Availability is still loading. Wait for it to finish before requesting.";
    } else if (hasRange && !selectedRangeAvailable) {
      errors.availability =
        "Some nights in your selection are no longer available. Choose different dates.";
    }
    if (!hasPrice) {
      errors.price = "This stay cannot accept booking requests right now.";
    }
    if (maxGuests === null) {
      errors.capacity =
        "Guest capacity has not been provided for this stay, so booking requests are unavailable.";
    }
    if (!isValidPhone(guestPhone)) {
      errors.phone = "Enter a valid phone number with at least 7 digits.";
    }
    if (guestMessage.length > 2000) {
      errors.message = "Keep your message under 2,000 characters.";
    }

    setFieldErrors(errors);
    setBookingError("");
    if (Object.keys(errors).length > 0) {
      return;
    }

    setSubmitting(true);
    try {
      const booking = await createBooking(listing.id, {
        check_in: toDateOnly(bookingRange.start),
        check_out: toDateOnly(bookingRange.end),
        guests,
        guest_phone: guestPhone.trim(),
        guest_message: guestMessage.trim() || undefined,
      });
      setCreatedBooking(booking);
    } catch (requestError) {
      if (requestError.status === 401) {
        setAuthExpired(true);
        setBookingError(
          "Your session expired. Sign in again to send this request.",
        );
      } else if (requestError.status === 409) {
        setBookingError(
          "Those dates are no longer available. We've refreshed the calendar — choose different dates or try again.",
        );
        refreshAvailability();
      } else {
        setBookingError(requestError.message);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
        <Link to="/" className="hover:text-earth">
          Stays
        </Link>
        <span className="px-2">/</span>
        {category}
        <span className="px-2">/</span>
        <span className="text-earth">{title}</span>
      </p>

      <p className="mt-6 text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
        {category}
      </p>
      <h1 className="mt-1 font-display text-3xl font-bold tracking-tight text-ink sm:text-5xl">
        {title}
      </h1>
      <p className="mt-2 text-sm text-sand">
        {locationText || "Location unavailable"}
      </p>
      {capacityParts.length > 0 && (
        <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium text-earth/80">
          {capacityParts.map((part, index) => (
            <span key={part} className="inline-flex items-center gap-2">
              {index > 0 && (
                <span aria-hidden="true" className="text-sand">
                  ·
                </span>
              )}
              {part}
            </span>
          ))}
        </p>
      )}

      {isOwner && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Link
            to={`/listings/${listing.id}/edit`}
            className="rounded-full bg-earth px-5 py-2 text-sm font-semibold text-linen transition hover:bg-ink"
          >
            Edit listing
          </Link>
          <button
            type="button"
            onClick={handleDelete}
            disabled={deleting}
            className="rounded-full border border-red-200 px-5 py-2 text-sm font-semibold text-red-700 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {deleting ? "Deleting…" : "Delete listing"}
          </button>
          <span className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
            You host this stay
          </span>
        </div>
      )}

      {deleteError && (
        <p
          role="alert"
          className="mt-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          {deleteError}
        </p>
      )}

      <ListingGallery
        images={listing.images}
        fallbackUrl={listing.image_url}
        title={title}
      />

      <div className="mt-10 grid gap-10 lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start">
        <section className="min-w-0 lg:col-start-1 lg:row-start-1">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-full bg-clay font-display text-lg font-bold text-earth">
              {hostName ? hostName.charAt(0).toUpperCase() : "?"}
            </div>
            <div>
              <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-sand">
                Hosted by
              </p>
              <p className="font-semibold text-earth">
                {hostName ? `@${hostName}` : "Host information unavailable"}
              </p>
            </div>
          </div>

          <h2 className="mt-8 font-display text-xl font-bold text-ink">
            About this stay
          </h2>
          <div className="relative mt-2">
            <p
              ref={descriptionRef}
              id="listing-description"
              className={`leading-7 text-earth/80 ${
                descriptionExpanded ? "" : "line-clamp-4"
              }`}
            >
              {description}
            </p>
            {descriptionOverflows && !descriptionExpanded && (
              <div
                aria-hidden="true"
                className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-linear-to-t from-linen to-transparent"
              />
            )}
          </div>
          {descriptionOverflows && (
            <button
              type="button"
              onClick={() => setDescriptionExpanded((current) => !current)}
              aria-expanded={descriptionExpanded}
              aria-controls="listing-description"
              className="mt-2 inline-flex items-center gap-1.5 rounded-full text-sm font-semibold text-earth underline-offset-4 transition hover:text-ink hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-earth"
            >
              {descriptionExpanded ? "Show less" : "Read more"}
              <ChevronDown
                aria-hidden="true"
                className={`h-4 w-4 transition-transform ${
                  descriptionExpanded ? "rotate-180" : ""
                }`}
              />
            </button>
          )}

          <AmenitiesSection amenities={listing.amenities} />

          <dl className="mt-8 grid grid-cols-2 gap-4 rounded-2xl bg-clay/60 p-5 sm:grid-cols-3">
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
                Category
              </dt>
              <dd className="mt-1 text-sm font-semibold text-earth">
                {category}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
                Country
              </dt>
              <dd className="mt-1 text-sm font-semibold text-earth">
                {listing.country || "Not provided"}
              </dd>
            </div>
            <div>
              <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
                Location
              </dt>
              <dd className="mt-1 text-sm font-semibold text-earth">
                {listing.location || "Not provided"}
              </dd>
            </div>
          </dl>
        </section>

        <section
          aria-labelledby="availability-heading"
          className="min-w-0 lg:col-start-1 lg:row-start-2"
        >
          <h2 id="availability-heading" className="sr-only">
            Choose your dates
          </h2>

          {availability.status === "error" ? (
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 sm:flex-row sm:items-center sm:justify-between"
            >
              <p>
                {availability.error ||
                  "We couldn't load availability for this stay."}{" "}
                Dates stay locked until it loads.
              </p>
              <button
                type="button"
                onClick={refreshAvailability}
                className="w-fit rounded-full border border-red-300 px-4 py-1.5 text-xs font-semibold text-red-700 transition hover:bg-red-100"
              >
                Try again
              </button>
            </div>
          ) : !availabilityReady ? (
            <p
              role="status"
              className="flex items-center gap-2 text-sm text-sand"
            >
              <span
                aria-hidden="true"
                className="size-1.5 animate-pulse rounded-full bg-sand"
              />
              Checking live availability for these months…
            </p>
          ) : null}

          <AvailabilityCalendar
            className="mt-4"
            value={bookingRange}
            onValueChange={handleRangeChange}
            month={calendarMonth}
            onMonthChange={setCalendarMonth}
            minDate={today}
            presets={DEFAULT_DATE_RANGE_PRESETS}
            getDateStatus={getDateStatus}
            isDateDisabled={isDateDisabled}
          />
        </section>

        <aside className="h-fit rounded-3xl border border-clay bg-white/70 p-5 shadow-sm lg:sticky lg:top-24 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <div>
            <p className="font-display text-2xl font-bold text-ink">
              {formatPrice(listing.price)}
            </p>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-2 rounded-2xl border border-clay bg-linen p-3">
            <div>
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
                Check-in
              </p>
              <p className="mt-0.5 text-sm font-semibold text-earth">
                {bookingRange
                  ? formatDate(bookingRange.start)
                  : "Not selected"}
              </p>
            </div>
            <div>
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
                Check-out
              </p>
              <p className="mt-0.5 text-sm font-semibold text-earth">
                {bookingRange
                  ? formatDate(bookingRange.end)
                  : "Not selected"}
              </p>
            </div>
          </div>

          <div className="mt-4 flex items-center justify-between gap-3 rounded-2xl border border-clay bg-linen px-3 py-2.5">
            <div>
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
                Guests
              </p>
              <p className="mt-0.5 text-sm font-semibold text-earth">
                {maxGuests === null
                  ? "Not provided"
                  : `${guests} ${guests === 1 ? "guest" : "guests"}`}
              </p>
              {maxGuests !== null && (
                <p className="mt-0.5 text-xs text-sand">
                  Up to {maxGuests} {maxGuests === 1 ? "guest" : "guests"}
                </p>
              )}
            </div>
            {maxGuests !== null && (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  aria-label="Remove a guest"
                  onClick={() => changeGuests(-1)}
                  disabled={guests <= 1}
                  className="inline-grid size-8 place-items-center rounded-full border border-clay bg-white text-earth transition hover:border-sand disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Minus className="size-3.5" />
                </button>
                <span
                  aria-live="polite"
                  className="w-7 text-center text-sm font-semibold text-ink"
                >
                  {guests}
                </span>
                <button
                  type="button"
                  aria-label="Add a guest"
                  onClick={() => changeGuests(1)}
                  disabled={guests >= maxGuests}
                  className="inline-grid size-8 place-items-center rounded-full border border-clay bg-white text-earth transition hover:border-sand disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Plus className="size-3.5" />
                </button>
              </div>
            )}
          </div>

          <p
            className={
              estimatedTotal !== null
                ? "mt-4 font-display text-lg font-bold text-ink"
                : "mt-4 text-sm text-sand"
            }
          >
            {estimatedTotal !== null
              ? `${formatAmount(estimatedTotal)} for ${nights} ${
                  nights === 1 ? "night" : "nights"
                }`
              : "Select dates to see the total."}
          </p>

          {maxGuests === null && (
            <p className="mt-4 rounded-2xl border border-clay bg-clay/50 p-4 text-sm leading-relaxed text-earth">
              Guest capacity has not been provided for this stay, so booking
              requests are unavailable. Contact the host for details.
            </p>
          )}

          {isOwner ? (
            <p className="mt-5 rounded-2xl border border-clay bg-clay/50 p-4 text-sm text-earth">
              You host this stay, so you cannot request a booking on it.
            </p>
          ) : createdBooking ? (
            <div className="mt-5 rounded-2xl border border-emerald-200 bg-emerald-50 p-5">
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-emerald-700">
                Request sent
              </p>
              <h3 className="mt-1 font-display text-xl font-bold text-ink">
                Pending confirmation
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-earth">
                Your request is with the host. They will confirm or decline
                it. Your dates are not reserved until the host confirms.
              </p>

              <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                    Check-in
                  </dt>
                  <dd className="mt-0.5 font-semibold text-earth">
                    {formatDateOnly(createdBooking.check_in)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                    Check-out
                  </dt>
                  <dd className="mt-0.5 font-semibold text-earth">
                    {formatDateOnly(createdBooking.check_out)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                    Nights
                  </dt>
                  <dd className="mt-0.5 font-semibold text-earth">
                    {createdBooking.total_nights}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                    Guests
                  </dt>
                  <dd className="mt-0.5 font-semibold text-earth">
                    {createdBooking.guests}
                  </dd>
                </div>
                <div className="col-span-2">
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-sand">
                    Total amount
                  </dt>
                  <dd className="mt-0.5 font-display text-lg font-bold text-ink">
                    {formatAmount(createdBooking.total_amount)}
                  </dd>
                </div>
              </dl>

              <p className="mt-3 break-all text-[11px] text-sand">
                Payment: Unpaid · Reference {createdBooking.id}
              </p>

              <div className="mt-4 flex flex-wrap gap-2">
                <Link
                  to="/my-bookings"
                  className="rounded-full bg-earth px-4 py-2 text-xs font-semibold text-linen transition hover:bg-ink"
                >
                  View My Bookings
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setCreatedBooking(null);
                    setBookingError("");
                  }}
                  className="rounded-full border border-clay px-4 py-2 text-xs font-semibold text-earth transition hover:border-sand"
                >
                  Request different dates
                </button>
              </div>
            </div>
          ) : authStatus === "loading" ? (
            <p className="mt-5 text-sm text-sand">
              Checking your session…
            </p>
          ) : !user || authExpired ? (
            <div className="mt-5 rounded-2xl border border-clay bg-clay/50 p-4">
              {authExpired && (
                <p className="text-sm leading-relaxed text-earth">
                  Your session expired. Sign in again to send this request.
                </p>
              )}
              <Link
                to={signInHref}
                className={`${
                  authExpired ? "mt-3 " : ""
                }inline-block rounded-full bg-earth px-5 py-2.5 text-sm font-semibold text-linen transition hover:bg-ink`}
              >
                Sign in to book
              </Link>
            </div>
          ) : maxGuests === null ? null : (
            <form
              className="mt-5 space-y-4"
              onSubmit={handleBookingSubmit}
              noValidate
            >
              <div>
                <label className={labelClass} htmlFor="guest-phone">
                  Phone number
                </label>
                <input
                  id="guest-phone"
                  name="guest_phone"
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  required
                  maxLength={30}
                  value={guestPhone}
                  onChange={(event) => {
                    setGuestPhone(event.target.value);
                    clearFieldError("phone");
                  }}
                  aria-invalid={Boolean(fieldErrors.phone)}
                  aria-describedby={
                    fieldErrors.phone ? "guest-phone-error" : undefined
                  }
                  placeholder="+91 98765 43210"
                  className={`${inputClass} ${
                    fieldErrors.phone ? "border-red-300" : ""
                  }`}
                />
                {fieldErrors.phone && (
                  <p
                    id="guest-phone-error"
                    className="mt-1 text-xs text-red-700"
                  >
                    {fieldErrors.phone}
                  </p>
                )}
              </div>

              <div>
                <label className={labelClass} htmlFor="guest-message">
                  Message to host{" "}
                  <span className="font-normal tracking-normal normal-case text-sand">
                    (optional)
                  </span>
                </label>
                <textarea
                  id="guest-message"
                  name="guest_message"
                  rows={3}
                  maxLength={2000}
                  value={guestMessage}
                  onChange={(event) => {
                    setGuestMessage(event.target.value);
                    clearFieldError("message");
                  }}
                  aria-invalid={Boolean(fieldErrors.message)}
                  aria-describedby={
                    fieldErrors.message ? "guest-message-error" : undefined
                  }
                  placeholder="Arrival time, special requests…"
                  className={inputClass}
                />
                <div className="mt-1 flex items-start justify-between gap-2">
                  {fieldErrors.message ? (
                    <p
                      id="guest-message-error"
                      className="text-xs text-red-700"
                    >
                      {fieldErrors.message}
                    </p>
                  ) : (
                    <span />
                  )}
                  <span className="text-[11px] text-sand">
                    {guestMessage.length}/2000
                  </span>
                </div>
              </div>

              {fieldErrors.range && (
                <p
                  role="alert"
                  className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
                >
                  {fieldErrors.range}
                </p>
              )}
              {fieldErrors.availability && (
                <p
                  role="alert"
                  className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
                >
                  {fieldErrors.availability}
                </p>
              )}
              {fieldErrors.price && (
                <p
                  role="alert"
                  className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
                >
                  {fieldErrors.price}
                </p>
              )}
              {bookingError && (
                <p
                  role="alert"
                  className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
                >
                  {bookingError}
                </p>
              )}

              <button
                type="submit"
                disabled={!canSubmit}
                className="w-full rounded-full bg-earth px-5 py-3 text-sm font-semibold text-linen transition hover:bg-ink disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? "Sending request…" : "Request to book"}
              </button>

              {!availabilityReady && !fieldErrors.availability && (
                <p className="text-center text-[11px] text-sand">
                  {availability.status === "error"
                    ? "Availability must load before you can request."
                    : "Checking availability…"}
                </p>
              )}
            </form>
          )}
        </aside>
      </div>

      <Suspense
        fallback={
          <div className="mt-10 h-[28rem] animate-pulse rounded-3xl bg-clay" />
        }
      >
        <ListingMap
          geometry={listing.geometry}
          location={locationText}
          locationPrecision={listing.location_precision}
        />
      </Suspense>

      <ReviewsSection listingId={listing.id} />
    </div>
  );
}
