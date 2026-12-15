import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { nightsBetween } from "devignerui/date-range";

import { AMENITIES } from "../amenities";
import { parseDateOnly } from "../bookingDates";
import { getListings, searchListings } from "../api";
import { LISTING_CATEGORIES } from "../categories";
import ListingCard from "../components/ListingCard";
import ListingImage from "../components/ListingImage";
import { Alert, AlertDescription, AlertTitle } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { formatPrice } from "../format";

const CATEGORIES = ["All", ...LISTING_CATEGORIES];

// The API returns the newest stays first. Pull the three leading entries out
// of the opening row and slot them near the middle of the run instead, so the
// first impression (and the featured collage) uses a more varied set of homes.
function moveLeadingStaysToMiddle(items) {
  if (items.length < 8) {
    return items;
  }

  const leading = items.slice(0, 3);
  const remaining = items.slice(3);
  const insertAt = Math.floor(remaining.length / 2);

  return [
    ...remaining.slice(0, insertAt),
    ...leading,
    ...remaining.slice(insertAt),
  ];
}

function FeaturedStays({ listings }) {
  return (
    <section className="mx-auto max-w-7xl px-4 pt-12 sm:px-6">
      <div className="mb-5 flex items-end justify-between">
        <div>
          <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
            Featured stays
          </p>
          <h2 className="mt-1 font-display text-2xl font-bold text-ink">
            Handpicked for you
          </h2>
        </div>
        <a
          href="#all-stays"
          className="text-sm font-semibold text-earth hover:text-ink"
        >
          View all
        </a>
      </div>

      <div className="grid gap-4 md:h-[50rem] md:grid-cols-4 md:grid-rows-2">
        {listings.map((listing, index) => {
          const location = [listing.location, listing.country]
            .filter(Boolean)
            .join(", ");
          const isLarge = index === 0;
          const isWide = index === 1;

          return (
            <Link
              key={listing.id}
              to={`/listings/${listing.id}`}
              className={`group relative aspect-square overflow-hidden rounded-2xl md:aspect-auto ${
                isLarge
                  ? "md:col-span-2 md:row-span-2"
                  : isWide
                    ? "md:col-span-2"
                    : ""
              }`}
            >
              <ListingImage
                src={listing.image_url}
                alt={listing.title || "EazyInvites listing"}
                className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
              />
              <div className="absolute inset-0 bg-linear-to-t from-black/60 via-black/10 to-transparent" />
              <div className="absolute inset-x-4 bottom-4 text-linen sm:inset-x-5 sm:bottom-5">
                <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-linen/75">
                  {location || "Location unavailable"}
                </p>
                <h3
                  className={`mt-1 font-display font-bold ${
                    isLarge ? "text-2xl" : isWide ? "text-xl" : "text-base"
                  }`}
                >
                  {listing.title || "Untitled stay"}
                </h3>
                <p className="mt-1 text-sm text-linen/85">
                  {formatPrice(listing.price)}
                </p>
              </div>
            </Link>
          );
        })}
      </div>
    </section>
  );
}

const EMPTY_SEARCH = { q: "", max_price: "", guests: "", amenity: "", check_in: "", check_out: "" };
const SEARCH_INPUT = "h-10 w-full rounded-xl border border-clay bg-white/70 px-3 text-sm text-ink";

function LoadingGrid() {
  return (
    <div
      aria-label="Loading stays"
      className="grid grid-cols-1 gap-x-5 gap-y-8 sm:grid-cols-2 lg:grid-cols-4"
    >
      {Array.from({ length: 8 }, (_, index) => (
        <div key={index}>
          <div className="aspect-square animate-pulse rounded-2xl bg-clay" />
          <div className="mt-3 h-2.5 w-1/2 animate-pulse rounded bg-clay" />
          <div className="mt-2 h-3.5 w-3/4 animate-pulse rounded bg-clay" />
          <div className="mt-2 h-3 w-1/3 animate-pulse rounded bg-clay" />
        </div>
      ))}
    </div>
  );
}

export default function BrowsePage() {
  const [searchParams] = useSearchParams();
  const { hash } = useLocation();
  const categoryParam = searchParams.get("category");

  const [listings, setListings] = useState([]);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [category, setCategory] = useState(
    categoryParam && LISTING_CATEGORIES.includes(categoryParam)
      ? categoryParam
      : "All"
  );
  const [reloadKey, setReloadKey] = useState(0);

  // Footer links can deep-link into a category, e.g. /?category=Houseboat.
  useEffect(() => {
    if (categoryParam && LISTING_CATEGORIES.includes(categoryParam)) {
      setCategory(categoryParam);
    }
  }, [categoryParam]);

  // Deep links such as /?category=Houseboat#all-stays should land on the grid
  // once the listings, and the featured row above it, have rendered.
  useEffect(() => {
    if (status !== "ready" || hash !== "#all-stays") {
      return;
    }

    document
      .getElementById("all-stays")
      ?.scrollIntoView({ behavior: "instant", block: "start" });
  }, [status, hash, categoryParam]);

  const [search, setSearch] = useState(EMPTY_SEARCH);
  const [searchStatus, setSearchStatus] = useState("idle");
  const [searchError, setSearchError] = useState("");
  const [searchResults, setSearchResults] = useState(null);
  const [appliedSearch, setAppliedSearch] = useState(null);
  const [priceSort, setPriceSort] = useState("");

  useEffect(() => {
    let active = true;
    setStatus("loading");
    setError("");

    getListings()
      .then((data) => {
        if (!active) return;
        setListings(data);
        setStatus("ready");
      })
      .catch((requestError) => {
        if (!active) return;
        setError(requestError.message);
        setStatus("error");
      });

    return () => {
      active = false;
    };
  }, [reloadKey]);

  const destinations = useMemo(() => {
    const locations = listings.flatMap((listing) => listing.location?.split(",") ?? []);
    return [...new Set(locations.map((location) => location.trim()).filter(Boolean))]
      .sort((a, b) => a.localeCompare(b));
  }, [listings]);
  const hasSearch = Object.values(search).some((value) => value.trim());
  const checkIn = parseDateOnly(appliedSearch?.check_in);
  const checkOut = parseDateOnly(appliedSearch?.check_out);
  const stayNights = checkIn && checkOut ? nightsBetween(checkIn, checkOut) : 0;
  const bookingParams = new URLSearchParams(
    Object.entries(appliedSearch ?? {}).filter(([key, value]) =>
      ["check_in", "check_out", "guests"].includes(key) && value,
    ),
  ).toString();

  function setSearchField(event) {
    const { name, value } = event.target;
    setSearch((current) => ({ ...current, [name]: value }));
  }

  async function handleSearch(event) {
    event.preventDefault();
    if (!hasSearch || searchStatus === "loading") return;

    setSearchStatus("loading");
    setSearchError("");
    setSearchResults(null);
    setAppliedSearch(null);
    try {
      const q = search.q.trim();
      const destination = destinations.find((place) => place.toLowerCase() === q.toLowerCase());
      const filters = { ...search, q: destination ? "" : q, destination };
      setSearchResults(await searchListings(filters));
      setAppliedSearch(filters);
      setCategory("All");
      setSearchStatus("ready");
    } catch (error) {
      setSearchError(error.message);
      setSearchStatus("error");
    }
  }

  function clearSearch() {
    setSearch(EMPTY_SEARCH);
    setSearchResults(null);
    setAppliedSearch(null);
    setSearchError("");
    setSearchStatus("idle");
  }

  const orderedListings = useMemo(
    () => moveLeadingStaysToMiddle(listings),
    [listings]
  );
  const sourceListings = searchResults ?? orderedListings;
  let visibleListings =
    category === "All"
      ? sourceListings
      : sourceListings.filter((listing) => listing.category === category);
  if (priceSort) {
    visibleListings = visibleListings.toSorted((a, b) => {
      if (a.price == null) return b.price == null ? 0 : 1;
      if (b.price == null) return -1;
      return priceSort === "ascending" ? a.price - b.price : b.price - a.price;
    });
  }

  return (
    <>
      <section className="relative -mt-16 flex min-h-screen items-center justify-center overflow-hidden">
        <img
          src="/images/hero-homestay.jpg"
          alt=""
          aria-hidden="true"
          className="absolute inset-0 h-full w-full object-cover"
        />
        <div className="absolute inset-0 bg-linear-to-b from-black/15 via-black/35 to-black/60" />
        <div className="relative mx-auto w-full max-w-6xl px-4 py-24 text-center text-linen sm:px-6">
          <p className="font-display text-4xl font-bold leading-none tracking-tight text-linen/90 sm:text-6xl lg:text-7xl">
            The world's finest homes
          </p>
          <h1 className="mt-1 font-display text-4xl font-bold leading-tight tracking-tight sm:text-6xl lg:text-7xl">
            yours to{" "}
            <em className="font-serif font-semibold italic text-sand">stay.</em>
          </h1>
          <a
            href="#all-stays"
            className="mt-10 inline-block rounded-full bg-linen px-8 py-3.5 text-sm font-semibold text-earth transition hover:-translate-y-0.5 hover:bg-clay"
          >
            Explore stays
          </a>
        </div>
      </section>

      {status === "ready" && listings.length >= 4 && (
        <FeaturedStays listings={orderedListings.slice(0, 4)} />
      )}

      <section
        id="all-stays"
        className="mx-auto max-w-7xl scroll-mt-20 px-4 py-12 sm:px-6"
      >
        <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-sand">
              {searchResults !== null ? "Search results" : "All stays"}
            </p>
            <h2 className="mt-1 font-display text-2xl font-bold text-ink sm:text-3xl">
              {searchResults !== null
                ? "Stays that match your search"
                : "Find your next escape"}
            </h2>
          </div>
          {status === "ready" && sourceListings.length > 0 && (
            <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-sand">
              {visibleListings.length} stay
              {visibleListings.length === 1 ? "" : "s"}
            </p>
          )}
        </div>

        <form onSubmit={handleSearch} className="mb-5 space-y-3">
          <fieldset disabled={searchStatus === "loading"} className="space-y-3">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-[minmax(0,2fr)_1fr_1fr_1fr]">
              <label className="col-span-2 space-y-1 text-xs font-semibold text-earth sm:col-span-1">
                <span>Destination or keyword</span>
                <Input
                  name="q"
                  type="search"
                  list="stay-destinations"
                  value={search.q}
                  onChange={setSearchField}
                  maxLength={160}
                  aria-label="Search stays"
                  placeholder="Goa, Alibaug, or coastal villa"
                  className={SEARCH_INPUT}
                />
                <datalist id="stay-destinations">
                  {destinations.map((destination) => (
                    <option key={destination} value={destination} />
                  ))}
                </datalist>
              </label>
              <label className="space-y-1 text-xs font-semibold text-earth">
                <span>Check-in</span>
                <Input
                  name="check_in"
                  type="date"
                  required={Boolean(search.check_out)}
                  value={search.check_in}
                  onChange={setSearchField}
                  className={SEARCH_INPUT}
                />
              </label>
              <label className="space-y-1 text-xs font-semibold text-earth">
                <span>Checkout</span>
                <Input
                  name="check_out"
                  type="date"
                  required={Boolean(search.check_in)}
                  value={search.check_out}
                  onChange={setSearchField}
                  className={SEARCH_INPUT}
                />
              </label>
              <label className="space-y-1 text-xs font-semibold text-earth">
                <span>Guests</span>
                <Input
                  name="guests"
                  type="number"
                  min="1"
                  step="1"
                  value={search.guests}
                  onChange={setSearchField}
                  className={SEARCH_INPUT}
                />
              </label>
            </div>
            <div className="flex flex-wrap items-end gap-3">
              <label className="space-y-1 text-xs font-semibold text-earth">
                <span>Max nightly price (₹)</span>
                <Input
                  name="max_price"
                  type="number"
                  min="0"
                  step="1"
                  value={search.max_price}
                  onChange={setSearchField}
                  className={SEARCH_INPUT}
                />
              </label>
              <label className="space-y-1 text-xs font-semibold text-earth">
                <span>Amenity</span>
                <select
                  name="amenity"
                  value={search.amenity}
                  onChange={setSearchField}
                  className={SEARCH_INPUT}
                >
                  <option value="">Any amenity</option>
                  {AMENITIES.map(({ key, label }) => <option key={key} value={key}>{label}</option>)}
                </select>
              </label>
              <Button type="submit" disabled={!hasSearch} className="h-11 rounded-full bg-earth px-6 text-linen hover:bg-ink">
                {searchStatus === "loading" ? "Searching…" : "Search"}
              </Button>
              {(hasSearch || searchResults !== null) && (
                <Button type="button" variant="ghost" onClick={clearSearch} className="h-11 rounded-full px-4 text-earth">
                  Clear
                </Button>
              )}
            </div>
          </fieldset>
        </form>

        <label className="mb-4 inline-flex items-center gap-2 text-xs font-semibold text-earth">
          Sort by
          <select value={priceSort} onChange={(event) => setPriceSort(event.target.value)} className={SEARCH_INPUT}>
            <option value="">Recommended</option>
            <option value="ascending">Nightly price: low to high</option>
            <option value="descending">Nightly price: high to low</option>
          </select>
        </label>

        {searchError && (
          <Alert variant="destructive" className="mb-5 border-red-200">
            <AlertTitle>Search could not be completed</AlertTitle>
            <AlertDescription>{searchError}</AlertDescription>
          </Alert>
        )}

        <div className="no-scrollbar mb-7 flex gap-2 overflow-x-auto pb-2">
          {CATEGORIES.map((name) => {
            const active = category === name;
            return (
              <button
                key={name}
                type="button"
                onClick={() => setCategory(name)}
                className={`shrink-0 rounded-full border px-4 py-2 text-xs font-semibold transition ${
                  active
                    ? "border-earth bg-earth text-linen"
                    : "border-clay bg-white/60 text-earth hover:border-sand"
                }`}
              >
                {name}
              </button>
            );
          })}
        </div>

        {(status === "loading" || searchStatus === "loading") && <LoadingGrid />}

        {status === "error" && (
          <div className="rounded-3xl border border-clay bg-white/60 px-6 py-14 text-center">
            <p className="font-display text-xl font-semibold text-ink">
              We couldn't load the stays
            </p>
            <p className="mx-auto mt-2 max-w-md text-sm text-sand">
              {error || "The listings API is unavailable."}
            </p>
            <button
              type="button"
              onClick={() => setReloadKey((key) => key + 1)}
              className="mt-6 rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
            >
              Try again
            </button>
          </div>
        )}

        {status === "ready" && searchStatus !== "loading" &&
          (visibleListings.length === 0 ? (
            <div className="rounded-3xl border border-clay bg-white/60 px-6 py-14 text-center">
              <p className="font-display text-xl font-semibold text-ink">
                {searchResults !== null
                  ? searchResults.length === 0
                    ? "No stays matched your search."
                    : `No stays in ${category} for this search.`
                  : listings.length === 0
                    ? "No stays are available yet."
                    : `No stays in ${category} yet.`}
              </p>
              <p className="mx-auto mt-2 max-w-md text-sm text-sand">
                {searchResults !== null
                  ? searchResults.length === 0
                    ? "Try different keywords or adjust your filters."
                    : "Try another category or browse every result."
                  : listings.length === 0
                    ? "Check back once hosts publish their homes."
                    : "Try another category or browse every stay."}
              </p>
              <div className="mt-6 flex flex-wrap justify-center gap-3">
                {category !== "All" && (
                  <button
                    type="button"
                    onClick={() => setCategory("All")}
                    className="rounded-full bg-earth px-6 py-3 text-sm font-semibold text-linen transition hover:bg-ink"
                  >
                    Show all categories
                  </button>
                )}
                {searchResults !== null && (
                  <button
                    type="button"
                    onClick={clearSearch}
                    className="rounded-full border border-clay px-6 py-3 text-sm font-semibold text-earth transition hover:border-sand"
                  >
                    Clear search
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-x-5 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
              {visibleListings.map((listing) => (
                <ListingCard key={listing.id} listing={listing} search={bookingParams} stayNights={stayNights} />
              ))}
            </div>
          ))}
      </section>
    </>
  );
}
