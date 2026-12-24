import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { nightsBetween } from "devignerui/date-range";
import { ArrowDownUp, SlidersHorizontal, X } from "lucide-react";

import { AMENITIES } from "../amenities";
import { parseDateOnly } from "../bookingDates";
import { getListings, searchListings } from "../api";
import { LISTING_CATEGORIES } from "../categories";
import ListingCard from "../components/ListingCard";
import ListingImage from "../components/ListingImage";
import { useSearchCatalog } from "../useSearchCatalog";
import StaySearch from "../components/StaySearch";
import { Alert, AlertDescription, AlertTitle } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "../components/ui/sheet";
import { formatAmount, formatPrice } from "../format";

const PAGE_SIZE = 24;
const CATEGORIES = ["All", ...LISTING_CATEGORIES];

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
          <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-umber">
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

const EMPTY_SEARCH = { q: "", destination: "", max_price: "", adults: "", children: "", amenity: "", check_in: "", check_out: "" };
const SEARCH_INPUT = "h-10 w-full rounded-xl border border-clay bg-white/70 px-3 text-sm text-ink";
const FILTER_DEFAULTS = { max_price: "", amenity: "" };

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

export default function BrowsePage({ searchSlot }) {
  const searchHandoffRef = useRef(null);
  const [searchParams] = useSearchParams();
  const { hash } = useLocation();
  const categoryParam = searchParams.get("category");

  const [listings, setListings] = useState([]);
  const rawPage = Number(searchParams.get("page"));
  const page = Number.isSafeInteger(rawPage) && rawPage > 0 && rawPage <= 1000000 ? rawPage : 1;
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const navigate = useNavigate();
  const category = LISTING_CATEGORIES.includes(categoryParam) ? categoryParam : "All";
  const priceSort = ["ascending", "descending"].includes(searchParams.get("sort"))
    ? searchParams.get("sort") : "";
  const criteria = new URLSearchParams();
  for (const key of Object.keys(EMPTY_SEARCH)) {
    const value = searchParams.get(key);
    if (value) criteria.set(key, value);
  }
  const searchKey = criteria.toString();
  const useResults = Boolean(searchKey || priceSort || category !== "All" || page > 1);
  const committed = useMemo(() => ({
    ...EMPTY_SEARCH, ...Object.fromEntries(new URLSearchParams(searchKey)),
  }), [searchKey]);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (status !== "ready" || hash !== "#all-stays") {
      return;
    }

    document
      .getElementById("all-stays")
      ?.scrollIntoView({ behavior: "instant", block: "start" });
  }, [status, hash, categoryParam, searchKey]);

  const [search, setSearch] = useState(committed);
  const [searchStatus, setSearchStatus] = useState("idle");
  const [searchError, setSearchError] = useState("");
  const [searchResults, setSearchResults] = useState(null);
  const [appliedSearch, setAppliedSearch] = useState(null);
  const [showHeaderSearch, setShowHeaderSearch] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [filterDraft, setFilterDraft] = useState(FILTER_DEFAULTS);

  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => {
      setShowHeaderSearch(!entry.isIntersecting && entry.boundingClientRect.bottom <= 64);
    }, { rootMargin: "-64px 0px 0px 0px" });
    observer.observe(searchHandoffRef.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    let active = true;
    setStatus("loading");
    setError("");

    getListings(PAGE_SIZE + 1)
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

  const checkIn = parseDateOnly(appliedSearch?.check_in);
  const checkOut = parseDateOnly(appliedSearch?.check_out);
  const stayNights = checkIn && checkOut ? nightsBetween(checkIn, checkOut) : 0;
  const bookingParams = new URLSearchParams(
    Object.entries(appliedSearch ?? {}).filter(([key, value]) =>
      ["check_in", "check_out", "guests"].includes(key) && value,
    ),
  ).toString();

  function updateSearch(fields) {
    setSearch((current) => ({ ...current, ...fields }));
  }

  useEffect(() => {
    setSearch(committed);
    setSearchError("");
    setSearchResults(null);
    setAppliedSearch(null);
    if (!useResults) {
      setSearchStatus("idle");
      return;
    }
    let active = true;
    const { adults, children, ...fields } = committed;
    const filters = {
      ...fields, q: fields.destination ? "" : fields.q.trim(),
      guests: Number(adults) + Number(children) || undefined,
    };
    setSearchStatus("loading");
    searchListings({
      ...filters, category: category === "All" ? undefined : category,
      sort: priceSort, offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1,
    })
      .then((data) => {
        if (!active) return;
        setSearchResults(data);
        setAppliedSearch(filters);
        setSearchStatus("ready");
      })
      .catch((error) => {
        if (!active) return;
        setSearchStatus("error");
        setSearchError(error.message);
      });
    return () => { active = false; };
  }, [committed, useResults, category, priceSort, page, reloadKey]);

  function updateUrl(next, categoryName, sort, scroll = false, targetPage = 1) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(next)) {
      if (value.trim()) params.set(key, value.trim());
    }
    if (categoryName !== "All") params.set("category", categoryName);
    if (targetPage > 1) params.set("page", targetPage);
    if (sort) params.set("sort", sort);
    navigate({ search: params.toString(), hash: "#all-stays" }, { preventScrollReset: true });
    if (scroll) document.getElementById("all-stays")?.scrollIntoView({ block: "start" });
  }

  function setCategory(value) { updateUrl(committed, value, priceSort); }
  function setPriceSort(value) { updateUrl(committed, category, value); }
  function runSearch(next, scroll = false) {
    if (searchStatus === "error") setReloadKey((key) => key + 1);
    updateUrl(next, scroll ? "All" : category, priceSort, scroll);
  }

  function clearSearch() {
    setSearch(EMPTY_SEARCH);
    updateUrl(EMPTY_SEARCH, "All", "");
  }

  function applyFilters(filters) {
    const next = { ...search, ...filters };
    updateSearch(filters);
    setFiltersOpen(false);
    runSearch(next);
  }

  const activeFilters = [
    ...(appliedSearch?.max_price ? [{ key: "max_price", label: `Up to ${formatAmount(Number(appliedSearch.max_price))} / night` }] : []),
    ...(appliedSearch?.amenity ? [{ key: "amenity", label: AMENITIES.find((item) => item.key === appliedSearch.amenity)?.label }] : []),
  ];

  const orderedListings = useMemo(
    () => moveLeadingStaysToMiddle(listings.slice(0, PAGE_SIZE)), [listings],
  );
  const sourceListings = useResults ? searchResults ?? [] : listings;
  const resultsStatus = useResults ? searchStatus : status;
  const visibleListings = useResults ? sourceListings.slice(0, PAGE_SIZE) : orderedListings;
  const hasNext = sourceListings.length > PAGE_SIZE;
  const catalog = useSearchCatalog(listings, search.q, PAGE_SIZE);

  return (
    <>
      {searchSlot && showHeaderSearch && createPortal(
        <StaySearch inHeader catalog={catalog} search={search} onChange={updateSearch}
          busy={searchStatus === "loading"} onSearch={(next) => runSearch(next, true)} />,
        searchSlot,
      )}
      <section id="trip-search" className="relative z-10 -mt-16 flex min-h-[min(52rem,100svh)] items-center justify-center">
        <img
          src="/images/hero-homestay.jpg"
          alt=""
          aria-hidden="true"
          className="absolute inset-0 h-full w-full object-cover"
        />
        <div className="absolute inset-0 bg-linear-to-b from-black/15 via-black/35 to-black/60" />
        <div className="relative mx-auto w-full max-w-6xl -translate-y-28 px-4 py-24 text-center text-linen max-sm:[@media(max-height:740px)]:-translate-y-40 sm:-translate-y-12 sm:px-6">
          <p className="font-display text-4xl font-bold leading-none tracking-tight text-linen/90 sm:text-6xl lg:text-7xl">
            The world's finest homes
          </p>
          <h1 className="mt-1 font-display text-4xl font-bold leading-tight tracking-tight sm:text-6xl lg:text-7xl">
            yours to{" "}
            <em className="font-serif font-semibold italic text-sand">stay.</em>
          </h1>
          <StaySearch
            handoffRef={searchHandoffRef}
            catalog={catalog}
            search={search}
            onChange={updateSearch}
            onSearch={(next) => runSearch(next, true)}
            busy={searchStatus === "loading"}
          />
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
            <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-umber">
              {searchResults !== null ? "Search results" : "All stays"}
            </p>
            <h2 className="mt-1 font-display text-2xl font-bold text-ink sm:text-3xl">
              {searchResults !== null
                ? "Stays that match your search"
                : "Find your next escape"}
            </h2>
          </div>
          {resultsStatus === "ready" && sourceListings.length > 0 && (
            <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-umber">
              {(hasNext || page > 1) && "Showing "}{visibleListings.length} stay
              {visibleListings.length === 1 ? "" : "s"}
            </p>
          )}
        </div>

        <div className="mb-6 border-y border-clay/80 py-3">
          <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
            <div role="group" aria-label="Stay categories" className="no-scrollbar flex min-w-0 gap-2 overflow-x-auto py-0.5">
              {CATEGORIES.map((name) => (
                <button key={name} type="button" aria-pressed={category === name} onClick={() => setCategory(name)}
                  className={category === name
                    ? "shrink-0 rounded-full bg-ink px-4 py-2 text-xs font-semibold text-linen"
                    : "shrink-0 rounded-full border border-clay bg-white/50 px-4 py-2 text-xs font-semibold text-ink hover:border-sand"}>
                  {name}
                </button>
              ))}
            </div>
            <div className="flex shrink-0 items-center justify-between gap-2 md:border-l md:border-clay md:pl-3">
              <label className="inline-flex min-h-10 items-center gap-2 rounded-full border border-clay bg-white/60 px-3 text-xs font-semibold text-ink">
                <ArrowDownUp className="size-3.5 shrink-0" aria-hidden="true" />
                <span className="sr-only">Sort stays</span>
                <select className="min-w-0 bg-transparent py-2" value={priceSort} onChange={(event) => setPriceSort(event.target.value)}>
                  <option value="">Recommended</option>
                  <option value="ascending">Price low to high</option>
                  <option value="descending">Price high to low</option>
                </select>
              </label>

              <Sheet open={filtersOpen} onOpenChange={(open) => {
                if (open) setFilterDraft({ max_price: search.max_price, amenity: search.amenity });
                setFiltersOpen(open);
              }}>
                <SheetTrigger asChild>
                  <Button type="button" variant="outline" className="h-10 gap-2 rounded-full border-clay bg-linen text-ink">
                    <SlidersHorizontal className="size-4" aria-hidden="true" />
                    Filters
                    {activeFilters.length > 0 && <span className="rounded-full bg-ink px-1.5 py-0.5 text-[10px] text-linen">{activeFilters.length}</span>}
                  </Button>
                </SheetTrigger>
                <SheetContent className="bg-linen px-5 pt-6 sm:px-6">
                  <div className="pr-8">
                    <SheetTitle className="font-display text-xl font-bold">Filters</SheetTitle>
                    <SheetDescription>Narrow your results by nightly price or amenity.</SheetDescription>
                  </div>
                  <form className="flex min-h-0 flex-1 flex-col gap-5 pb-5" onSubmit={(event) => {
                    event.preventDefault();
                    applyFilters(filterDraft);
                  }}>
                    <fieldset className="space-y-5 overflow-y-auto" disabled={searchStatus === "loading"}>
                      <label className="block space-y-2 text-sm font-semibold text-ink">
                        <span>Max nightly price (₹)</span>
                        <Input type="number" min="0" step="1" placeholder="Any price" value={filterDraft.max_price}
                          onChange={(event) => setFilterDraft({ ...filterDraft, max_price: event.target.value })} className={SEARCH_INPUT} />
                      </label>
                      <label className="block space-y-2 text-sm font-semibold text-ink">
                        <span>Amenity</span>
                        <select value={filterDraft.amenity} onChange={(event) => setFilterDraft({ ...filterDraft, amenity: event.target.value })} className={SEARCH_INPUT}>
                          <option value="">Any amenity</option>
                          {AMENITIES.map(({ key, label }) => <option key={key} value={key}>{label}</option>)}
                        </select>
                      </label>
                    </fieldset>
                    <div className="mt-auto flex items-center justify-between gap-2 border-t border-clay pt-4">
                      <Button type="button" variant="ghost" onClick={() => setFilterDraft(FILTER_DEFAULTS)}>Reset filters</Button>
                      <Button type="submit" disabled={searchStatus === "loading"} className="rounded-full bg-ink px-5 text-linen">Apply filters</Button>
                    </div>
                  </form>
                </SheetContent>
              </Sheet>
            </div>
          </div>
          {(activeFilters.length > 0 || searchResults !== null) && (
            <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-clay/70 pt-3">
              {activeFilters.map(({ key, label }) => (
                <button key={key} type="button" disabled={searchStatus === "loading"} onClick={() => applyFilters({ [key]: "" })}
                  aria-label={`Remove filter: ${label}`} className="inline-flex items-center gap-1.5 rounded-full bg-clay px-3 py-1.5 text-xs font-semibold text-ink hover:bg-sand/45">
                  {label}<X className="size-3" aria-hidden="true" />
                </button>
              ))}
              {searchResults !== null && <button type="button" onClick={clearSearch} className="rounded-full px-2 py-1.5 text-xs font-semibold text-earth underline underline-offset-4">Clear search</button>}
            </div>
          )}
        </div>

        {searchError && (
          <Alert variant="destructive" className="mb-5 border-red-200">
            <AlertTitle>Search could not be completed</AlertTitle>
            <AlertDescription>{searchError}</AlertDescription>
            <button onClick={clearSearch} className="underline">Clear search</button>
          </Alert>
        )}

        {resultsStatus === "loading" && <LoadingGrid />}

        {!useResults && status === "error" && (
          <div className="rounded-3xl border border-clay bg-white/60 px-6 py-14 text-center">
            <p className="font-display text-xl font-semibold text-ink">
              We couldn't load the stays
            </p>
            <p className="mx-auto mt-2 max-w-md text-sm text-umber">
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

        {resultsStatus === "ready" &&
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
              <p className="mx-auto mt-2 max-w-md text-sm text-umber">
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
                <ListingCard key={listing.id} listing={listing} search={bookingParams} stayNights={stayNights} requestedGuests={appliedSearch?.guests} />
              ))}
            </div>
          ))}
        {resultsStatus === "ready" && (page > 1 || hasNext) && (
          <nav aria-label="Stay pages" className="mt-8 flex items-center justify-center gap-5">
            <Button disabled={page === 1} onClick={() => updateUrl(committed, category, priceSort, true, page - 1)}>Previous</Button>
            <span aria-live="polite">Page {page}</span>
            <Button disabled={!hasNext} onClick={() => updateUrl(committed, category, priceSort, true, page + 1)}>Next</Button>
          </nav>
        )}
      </section>
    </>
  );
}
